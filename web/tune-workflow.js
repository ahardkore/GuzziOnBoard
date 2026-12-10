/*
 * The guided tuning stepper, as a state machine the page and the tests share.
 *
 * POST /api/tune/sessions -> definition -> source -> [log] -> edits -> finalize is
 * five steps in a fixed order, and every one of them can refuse. The page needs to
 * know, from a `status` payload alone, which button may be pressed next, what the
 * operator has to type, and why the step after it is still locked. Doing that in
 * the DOM means the answer only exists in a browser, so the rules live here and
 * `web/app.js` only renders the result.
 *
 * The refusals themselves are the server's; this module never decides that a
 * build is safe. It decides what to *offer*, and it is deliberately pessimistic:
 *
 *   - a step can only be offered when the server's own `status` says the step
 *     before it is complete, so a stale page cannot jump ahead;
 *   - "accept the checksum repair" is a checkbox, never a default, because the
 *     repaired file is a different artifact with its own hash;
 *   - nothing in this module claims a flash. `flashOpen` is read from the
 *     readiness report and is false for every family today; if it ever becomes
 *     true, this file still refuses to offer a write, because writing an ECU is
 *     not implemented on this route at all.
 *
 * SPDX-License-Identifier: AGPL-3.0-only
 */
'use strict';

const TuneWorkflow = (() => {
  const STEPS = ['definition', 'source', 'edits', 'review', 'finalize'];

  const LABELS = {
    definition: 'Definition',
    source: 'Image',
    edits: 'Edits',
    review: 'Review',
    finalize: 'Build',
  };

  /** What each step means in one line, for the panel's own text. */
  const BLURBS = {
    definition: 'Pin one bundled XDF and hash its exact bytes.',
    source: 'Load the dump it will be applied to, and hash that too.',
    edits: 'State the cells and the evidence behind them.',
    review: 'Read the named diff and the plan hash before anything is built.',
    finalize: 'Repeat the liability acknowledgement; a new file is written.',
  };

  const DEFAULT_ACKNOWLEDGEMENT =
    'I understand modified maps can damage the engine and accept responsibility';

  function indexOf(step) {
    const at = STEPS.indexOf(step);
    return at < 0 ? -1 : at;
  }

  /**
   * Turn one `status` payload into everything the panel draws.
   *
   * `status` is what every /api/tune/* step returns under `status`, i.e.
   * `{completed, next_step, definition, source, changes, review, built, ...}`.
   * An absent payload means "no session yet", which is a legitimate state and
   * not an error: the panel offers exactly one thing, starting one.
   */
  function describe(status) {
    const current = status && typeof status === 'object' ? status : null;
    if (!current) {
      return {
        started: false,
        steps: STEPS.map((step) => ({
          step, label: LABELS[step], blurb: BLURBS[step],
          state: 'locked', blockedBy: 'no session',
        })),
        next: null,
        canStart: true,
        canBuild: false,
        acknowledgement: DEFAULT_ACKNOWLEDGEMENT,
        notes: [],
      };
    }

    const completed = Array.isArray(current.completed) ? current.completed : [];
    const nextStep = current.next_step || null;
    const nextAt = nextStep === null ? STEPS.length : indexOf(nextStep);

    const steps = STEPS.map((step, at) => {
      // A step is "current" only when every earlier step is complete; the
      // server already enforces that, and mirroring it here means a hand-edited
      // payload cannot light up a button the server would refuse. The same rule
      // decides "done": a payload that claims step 4 without step 1 is not a
      // session three quarters finished, and drawing it as one would hide a
      // corrupted status behind a progress bar.
      const earlier = STEPS.slice(0, at).every((name) => completed.indexOf(name) >= 0);
      const done = earlier && completed.indexOf(step) >= 0;
      const state = done ? 'done' : (step === nextStep && earlier ? 'current' : 'locked');
      return {
        step,
        label: LABELS[step],
        blurb: BLURBS[step],
        state,
        blockedBy: state === 'locked' ? `waiting for ${STEPS[Math.max(at - 1, 0)]}` : '',
        availableAt: at < nextAt,
      };
    });

    const review = current.review || null;
    const built = current.built || null;
    // `next_step` is the server's answer, but it is also a field in a payload
    // the page received. A build is only offered when the four earlier steps
    // are complete *in the payload itself*, so a stale or hand-edited status
    // cannot produce a request the server would refuse.
    const prerequisitesDone = STEPS.slice(0, -1)
      .every((name) => completed.indexOf(name) >= 0);
    const notes = [];

    if (review && review.plan_sha256) {
      notes.push({
        kind: 'plan',
        text: `Reviewed plan ${String(review.plan_sha256).slice(0, 16)}`
          + ` — ${(review.changes || []).length} cell(s) against`
          + ` ${String((review.source || {}).sha256 || '').slice(0, 16)}.`,
      });
    }
    if (review && Array.isArray(review.changes)) {
      const quantised = review.changes.filter((change) => change.quantized);
      if (quantised.length) {
        notes.push({
          kind: 'warn',
          text: `${quantised.length} of ${review.changes.length} value(s) were quantised to`
            + ' the step this definition can store; the review shows the value that will be written.',
        });
      }
    }
    if (review && Array.isArray(review.warnings)) {
      review.warnings.forEach((warning) => notes.push({ kind: 'warn', text: warning }));
    }
    if (built) {
      notes.push({
        kind: 'built',
        text: `Built ${built.path} (${String(built.output_sha256 || '').slice(0, 16)}).`
          + ' A new file on this machine — not a motorcycle.',
      });
    }

    return {
      started: true,
      sessionId: current.session_id || '',
      make: current.make || '',
      profile: current.profile || '',
      steps,
      next: nextStep,
      canStart: false,
      canBuild: Boolean(review && review.plan_sha256 && nextStep === 'finalize'
        && prerequisitesDone),
      acknowledgement: DEFAULT_ACKNOWLEDGEMENT,
      notes,
    };
  }

  /**
   * Is the acknowledgement the operator typed the exact one the gate wants?
   *
   * The server compares the whole sentence, so the panel does too: a near-miss
   * is the single most likely wasted click in the whole flow, and saying so
   * before the request is better than a 400 that reads like a bug.
   */
  function acknowledgementAccepted(typed, expected) {
    const wanted = String(expected || DEFAULT_ACKNOWLEDGEMENT).trim();
    return String(typed || '').trim() === wanted;
  }

  /**
   * Which cells of a log-suggestion response a reviewer may accept.
   *
   * A candidate whose correction is inside one raw step is not offered at all,
   * because the build would either round back to the stored value or land
   * somewhere the review never showed. `not_representable` counts those, and
   * the panel has to say the number out loud rather than silently dropping it.
   */
  function summariseSuggestions(report) {
    if (!report || typeof report !== 'object') {
      return { offered: [], notRepresentable: 0, text: 'No log was analysed yet.' };
    }
    const offered = Array.isArray(report.candidates) ? report.candidates.slice() : [];
    const blocked = Array.isArray(report.cells)
      ? report.cells.filter((cell) => cell && cell.offerable === false).length
      : Number(report.not_representable || 0);
    const parts = [];
    parts.push(offered.length
      ? `${offered.length} cell(s) can be edited from this log.`
      : 'This log supports no representable edit.');
    if (blocked) {
      parts.push(`${blocked} cell(s) differ by less than one raw step and are`
        + ' reported but not offered.');
    }
    if (Number(report.rows_used) === 0) {
      parts.push('No sample landed inside the table under the current filters.');
    }
    return {
      offered,
      notRepresentable: blocked,
      text: parts.join(' '),
    };
  }

  /** The `changes` array for the cells that were ticked, and nothing else. */
  function acceptedChanges(offered, acceptedCells) {
    const wanted = Array.isArray(acceptedCells) ? acceptedCells : [];
    return (Array.isArray(offered) ? offered : [])
      .filter((candidate) => wanted.indexOf(candidate._cell) >= 0)
      .map((candidate) => ({
        kind: candidate.kind,
        id: candidate.id,
        row: candidate.row,
        col: candidate.col,
        expected_raw: candidate.expected_raw,
        value: candidate.value,
      }));
  }

  /**
   * Read the readiness report into the rows the panel shows before a session.
   *
   * The point of showing this first is that most bikes cannot be tuned at all,
   * and finding that out after three steps is worse than finding it out here.
   */
  function profileEditStage(profile) {
    var stages = (profile && profile.stages) || [];
    for (var i = 0; i < stages.length; i += 1) {
      if (stages[i] && stages[i].stage === 'edit') return stages[i].status;
    }
    return null;
  }

  function readinessRows(report) {
    const makes = (report && Array.isArray(report.makes)) ? report.makes : [];
    return makes.map((make) => {
      const profiles = Array.isArray(make.profiles) ? make.profiles : [];
      const blocked = profiles
        .map((profile) => (profile.first_blocker || {}).stage)
        .filter(Boolean);
      const first = blocked.length ? blocked[0] : 'ready';
      return {
        make: make.make,
        models: make.model_count,
        // Two different questions, kept apart: a definition makes a make
        // startable, and the edit stage additionally needs a checksum path.
        editable: typeof make.tunable_now === 'boolean'
          ? make.tunable_now
          : profiles.some((profile) => profileEditStage(profile) === 'offline'),
        definitionFamilies: Array.isArray(make.definition_families)
          ? make.definition_families
          : profiles.filter((profile) => (profile.definitions || []).length)
            .map((profile) => profile.family),
        blockedFamilies: Array.isArray(make.blocked_families) ? make.blocked_families : [],
        profiles: profiles.length,
        firstBlocker: first,
        // A make is only startable when some profile names a definition; the
        // server refuses the rest, so offering them would be a dead end.
        startable: typeof make.startable === 'boolean'
          ? make.startable
          : profiles.some((profile) => (profile.definitions || []).length > 0),
      };
    });
  }

  return {
    STEPS,
    LABELS,
    DEFAULT_ACKNOWLEDGEMENT,
    describe,
    acknowledgementAccepted,
    summariseSuggestions,
    acceptedChanges,
    readinessRows,
  };
})();

if (typeof module !== 'undefined' && module.exports) module.exports = TuneWorkflow;
