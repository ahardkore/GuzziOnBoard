/* GuzziOnBoard guided tuning workflow panel controller.
 *
 * Loaded immediately after web/app-shell.js (and after web/tune-workflow.js).
 */
'use strict';

/* ------------------------------------------------- guided tune workflow --
 *
 * The stepper rules live in web/tune-workflow.js so the tests can read the same
 * answer the page draws; this block only renders and calls. The order of the
 * steps, and the refusals behind them, are the server's (see
 * guzzionboard/tune_workflow.py): every handler below just passes `status`
 * through the module and redraws.
 */
const tuneFlow = (() => {
  const flow = {
    status: null,
    readiness: null,
    suggestions: null,
    chosen: { definition: '', image: '', make: '', profile: '', table: '' },
    accepted: [],
    lastChecksum: null,
    lastChecklist: null,
    lastChecklistFiles: null,
  };

  const out = (id) => document.getElementById(id);

  function fail(err) {
    const detail = (err && err.payload && err.payload.error) || (err && err.message) || 'failed';
    return `<div class="gate-card bad"><h4>Refused</h4><p class="small">${esc(detail)}</p></div>`;
  }

  function drawStepper(status) {
    const view = TuneWorkflow.describe(status);
    const host = out('tuneStepper');
    if (!host) return view;
    host.innerHTML = view.steps.map((step) => (
      `<div class="tune-step" data-state="${step.state}" data-step="${esc(step.step)}">`
      + `<b>${esc(step.label)}</b>`
      + `<span>${esc(step.state === 'done' ? 'done' : (step.blockedBy || step.blurb))}</span>`
      + '</div>'
    )).join('');
    return view;
  }

  function drawNotes(view, skip = []) {
    const host = out('tuneNotes');
    if (!host) return;
    host.innerHTML = (view.notes || []).filter((note) => skip.indexOf(note.kind) < 0).map((note) => (
      `<p class="${esc(note.kind)}">${esc(note.text)}</p>`
    )).join('');
  }

  function drawReadiness() {
    const host = out('tuneReadinessOut');
    if (!host || !flow.readiness) return;
    const rows = TuneWorkflow.readinessRows(flow.readiness)
      .filter((row) => row.startable);
    const summary = flow.readiness.summary || {};
    // The server counts these; deriving them here is how the panel once managed
    // to advertise a make the Start step then refused to open.
    const editableCount = summary.tunable_offline ?? rows.filter((row) => row.editable).length;
    const startableCount = summary.startable ?? rows.length;
    const stoppedAtEdit = rows.filter((row) => !row.editable);
    const authoredOnly = summary.editable_on_authored_only || [];
    host.innerHTML = `<p class="small">${esc(String(editableCount))} of `
      + `${esc(String(summary.makes ?? '?'))} makes have tables for offline editing`
      + (authoredOnly.length
        ? `, ${esc(String(authoredOnly.length))} of them only with unreviewed `
          + `definitions (${esc(authoredOnly.join(', '))}) and nothing certifies the result`
        : '')
      + `. ${esc(String(startableCount))} can start a session, because a definition is all a `
      + 'session needs until the edit stage. '
      + (stoppedAtEdit.length
        ? `${esc(stoppedAtEdit.map((row) => `${row.make} (${(row.blockedFamilies || [])
          .map((family) => family.family || family.stage || 'blocked').join(', ')
          || 'no checksum path'})`).join(', '))} `
          + 'stop at the edit stage: a definition ships but no checksum path does, so the '
          + 'build would produce a file nothing can certify. '
        : '')
      + `${esc(String(summary.flash_open ?? 0))} of ${esc(String(summary.profiles ?? '?'))} `
      + 'profiles have an open default flash gate. '
      + ((summary.source_authorizable_profiles || []).length
        ? `Documented-source session authorization is available for ${esc(summary.source_authorizable_profiles.join(', '))}; a local bench test is not a prerequisite. `
        : '')
      + 'Startable makes: '
      + esc(rows.map((row) => row.make).join(', ') || 'none')
      + '. Everything else is listed in Firmware &rarr; Maps with the stage that blocks it.</p>'
      // A profile count is not an ECU count. Where the server has a recorded
      // family census, say how many families the make actually spans and how
      // many of them can even get a definition - the rest are not "coming
      // later", they have no public layout to author from.
      + coverageSummary(flow.readiness)
      + containerEditorsSummary(flow.readiness);
    host.querySelectorAll('[data-jump-offline-editor]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (typeof window.openOfflineEditor === 'function') {
          window.openOfflineEditor(btn.getAttribute('data-jump-offline-editor'));
        }
      });
    });
  }

  function containerEditorsSummary(report) {
    const oem = Array.isArray(report && report.container_editors) ? report.container_editors : [];
    const am = Array.isArray(report && report.aftermarket_editors) ? report.aftermarket_editors : [];
    if (!oem.length && !am.length) return '';
    const xdfCount = oem.filter((e) => e.xdf_export).length;
    const totalIds = oem.reduce((acc, e) => acc + (Number(e.editable_map_ids) || 0), 0);
    const chips = [
      ...oem.slice(0, 6).map((e) => `<button type="button" class="btn small" data-jump-offline-editor="${esc(e.id)}">${esc(e.id)}</button>`),
      ...am.slice(0, 3).map((e) => `<button type="button" class="btn small" data-jump-offline-editor="${esc(e.id)}">${esc(e.id)}</button>`),
      '<button type="button" class="btn small" data-jump-offline-editor="">Browse all in Offline Editors &rarr;</button>',
    ].join(' ');
    return `<p class="small">Standalone offline editors (separate from the bundled XDF count above): `
      + `${esc(String(oem.length))} OEM container/flash editors (${esc(String(totalIds))} mapped IDs, `
      + `${esc(String(xdfCount))}/${esc(String(oem.length))} with TunerPro XDF export) and `
      + `${esc(String(am.length))} aftermarket/e-moto editors, plus read-only Yamaha RL78 `
      + 'inspection and RomRaider XML &rarr; XDF conversion.</p>'
      + `<div class="toolbar">${chips}</div>`;
  }

  function coverageSummary(report) {
    const makes = Array.isArray(report && report.makes) ? report.makes : [];
    const withCensus = makes.filter((make) => make.ecu_families
      && make.ecu_families.recorded);
    if (!withCensus.length) return '';
    const lines = withCensus.map((make) => {
      const coverage = make.ecu_families;
      const readable = coverage.families
        .filter((family) => family.definitions_can_be_authored)
        .map((family) => `${family.name} (${family.model_count} models)`);
      return `${esc(make.make)} spans ${esc(String(coverage.family_count))} ECU `
        + `families: ${readable.length
          ? `a dump can become a definition for ${esc(readable.join(', '))}`
          : 'none of them has a readable dump layout in this build'}`
        + (coverage.unresolved_models && coverage.unresolved_models.length
          ? `; ${esc(String(coverage.unresolved_models.length))} model(s) have no `
            + 'recorded hardware'
          : '');
    });
    return '<p class="small">' + lines.join(' ') + '. Tap a make in Firmware &rarr; '
      + 'Maps for the per-family limits.</p>';
  }

  function drawStart() {
    const host = out('tuneStepBody');
    if (!host) return;
    const makes = TuneWorkflow.readinessRows(flow.readiness || {})
      .filter((row) => row.startable);
    if (!makes.length) {
      host.innerHTML = '<div class="gate-card warn"><h4>No startable make in this build</h4>'
        + '<p class="small">No catalog make has both a definition and a checksum path here, '
        + 'so there is nothing to walk through. See docs/TUNING_PER_MOTORCYCLE.md.</p></div>';
      return;
    }
    const options = (flow.readiness.makes || [])
      .filter((make) => makes.some((row) => row.make === make.make))
      // An authored definition starts a session too, so it belongs in this list;
      // leaving it out made the panel promise a make its own Start step hid.
      .flatMap((make) => make.profiles
        .filter((profile) => (profile.definitions || []).length
          || (profile.authored_definitions || []).length)
        .map((profile) => `<option value="${esc(make.make + '|' + profile.profile)}">`
          + `${esc(make.make)} &middot; ${esc(profile.family)} (${esc(profile.profile)})`
          + `${(profile.definitions || []).length ? ''
            : profile.authored_definitions.some((row) => row.recovered)
              ? ' &middot; recovered, unreviewed' : ' &middot; authored here, unreviewed'}`
          + '</option>'));
    host.innerHTML = '<div class="toolbar">'
      + '<label class="inline">Make and ECU <select id="tuneMakeProfile">'
      + options.join('') + '</select></label>'
      + '<button type="button" class="btn primary" id="tuneStartBtn">Start a session</button>'
      + '</div>'
      + '<p class="muted small">A session holds the definition, image and edits by hash and '
      + 'expires after four hours.</p>';
    const button = out('tuneStartBtn');
    if (button) button.onclick = start;
  }

  async function start() {
    const pick = (out('tuneMakeProfile') || {}).value || '';
    const [make, profile] = pick.split('|');
    try {
      const result = await api('/api/tune/sessions', {
        method: 'POST', body: { make, profile },
      });
      flow.chosen.make = make;
      flow.chosen.profile = profile;
      await refresh(result.status);
      toast('Session started.', 'ok');
    } catch (err) {
      out('tuneStepBody').innerHTML = fail(err);
    }
  }

  function drawDefinition(status) {
    const host = out('tuneStepBody');
    const make = (flow.readiness.makes || []).find((entry) => entry.make === flow.chosen.make);
    const profile = make && make.profiles.find((entry) => entry.profile === flow.chosen.profile);
    const definitions = (profile && profile.definitions) || [];
    const authored = (profile && profile.authored_definitions) || [];
    host.innerHTML = '<h3>1. Definition</h3>'
      + '<p class="muted small">The definitions this make ships for its ECU family. The server '
      + 'hashes the exact bytes it parses, and the build later proves it used the same file.</p>'
      + (authored.length
        ? '<p class="muted small">An authored definition is listed too. Its tables are the '
          + 'author\'s claims, it is not part of the bundled library, and because it declares '
          + 'no checksum nothing certifies the result.</p>'
        : '')
      + '<div class="toolbar"><label class="inline">Definition <select id="tuneDefinition">'
      + definitions.map((row) => `<option value="${esc(row.xdf_filename)}">`
        + `${esc(row.xdf_filename)}${row.research_only ? ' (research only)' : ''}</option>`).join('')
      + authored.map((row) => `<option value="${esc(row.xdf_filename)}">`
        + `${esc(row.xdf_filename)} ${row.recovered ? '(recovered, not reviewed)' : '(authored, not reviewed)'}</option>`).join('')
      + '</select></label>'
      + '<button type="button" class="btn primary" id="tuneDefinitionBtn">Pin definition</button>'
      + '</div>'
      + (status.definition
        ? `<div class="gate-card ok"><h4>${esc(status.definition.filename)}</h4>`
          + `<p class="small">${esc(String(status.definition.tables))} tables &middot; `
          + `sha256 ${esc(String(status.definition.sha256).slice(0, 16))}</p></div>`
        : '');
    const button = out('tuneDefinitionBtn');
    if (button) {
      button.onclick = async () => {
        try {
          const result = await api('/api/tune/definition', {
            method: 'POST',
            body: { session_id: status.session_id, definition: out('tuneDefinition').value },
          });
          flow.chosen.definition = out('tuneDefinition').value;
          await refresh(result.status);
        } catch (err) { host.querySelector('#tuneStepBodyError')?.remove(); host.insertAdjacentHTML('beforeend', fail(err)); }
      };
    }
  }

  function drawSource(status) {
    const host = out('tuneStepBody');
    host.innerHTML = '<h3>2. Image</h3>'
      + '<p class="muted small">An existing dump of this ECU. The workflow hashes it and refuses '
      + 'edits against anything else; it never reads from a motorcycle itself.</p>'
      + '<div class="toolbar"><label class="inline">Image path '
      + `<input type="text" id="tuneImage" size="52" placeholder="~/.guzzionboard/images/....bin" `
      + `value="${esc(flow.chosen.image)}"></label>`
      + '<button type="button" class="btn small preset-fill-btn" data-preset-target="#tuneImage">'
      + 'Use Load Preset</button>'
      + '<button type="button" class="btn primary" id="tuneSourceBtn">Load image</button></div>'
      + (status.source
        ? `<div class="gate-card ok"><h4>Image loaded</h4><p class="small">`
          + `${esc(status.source.path)} &middot; ${esc(String(status.source.bytes))} bytes &middot; `
          + `sha256 ${esc(String(status.source.sha256).slice(0, 16))}</p></div>`
        : '');
    const button = out('tuneSourceBtn');
    if (button) {
      button.onclick = async () => {
        const path = (out('tuneImage') || {}).value.trim();
        flow.chosen.image = path;
        try {
          const result = await api('/api/tune/source', {
            method: 'POST', body: { session_id: status.session_id, path },
          });
          if (result.definition_matches_size === false) {
            toast('That image is not the size this definition describes.', 'bad');
          }
          await refresh(result.status);
        } catch (err) { host.insertAdjacentHTML('beforeend', fail(err)); }
      };
    }
  }

  function drawEdits(status) {
    const host = out('tuneStepBody');
    const review = status.review;
    host.innerHTML = '<h3>3. Edits</h3>'
      + '<p class="muted small">Start from an offline wideband log to get review-only proposals, '
      + 'then tick the cells you accept. Proposals that differ by less than one raw step are '
      + 'reported but not offered, because no edit can represent them. No edit is staged until you '
      + 'accept it, and the review below is the ordinary plan a hand-typed change would produce.</p>'
      + '<div class="toolbar"><label class="inline">Table '
      + `<input type="text" id="tuneTable" size="18" placeholder="0x6768 or a title" `
      + `value="${esc(flow.chosen.table)}"></label>`
      + '<label class="inline">Log file <input type="file" id="tuneLogFile" '
      + 'accept=".csv,.tsv,.msl,.MSL,.mlg,.MLG,.json,text/csv,application/json"></label>'
      + '<button type="button" class="btn" id="tuneSuggestBtn">Analyse log</button></div>'
      + '<div class="toolbar"><label class="inline">X column <input type="text" id="tuneLogX" '
      + 'size="8" value="rpm"></label>'
      + '<label class="inline">Y column <input type="text" id="tuneLogY" size="8" value="map"></label>'
      + '<label class="inline">Wideband column <input type="text" id="tuneLogAfr" size="10" '
      + 'value="wideband"></label>'
      + '<label class="inline">Target AFR column <input type="text" id="tuneLogTarget" size="10" '
      + 'value="target"></label>'
      + '<label class="inline">Unit <select id="tuneLogUnit"><option value="afr">AFR</option>'
      + '<option value="lambda">Lambda</option></select></label>'
      + '<label class="inline">Stoich <input type="number" id="tuneLogStoich" '
      + 'min="6" max="25" step="0.01" value="14.7" style="width:5em"></label>'
      + '<label class="inline">Binning <select id="tuneLogBinning"><option value="nearest">Nearest</option>'
      + '<option value="bilinear">Bilinear</option></select></label>'
      + '<label class="inline">Target const/table <input type="text" id="tuneLogTargetAlt" '
      + 'size="12" placeholder="13.2 or table name"></label></div>'
      + '<p class="muted small">Channel names must match the log\'s own columns; the analysis refuses '
      + 'a table whose axes repeat a breakpoint, because a cell could not be named uniquely.</p>'
      + '<div id="tuneSuggestions"></div>'
      + (review ? '<div id="tuneReviewBlock"></div>' : '');
    const button = out('tuneSuggestBtn');
    if (button) {
      button.onclick = async () => {
        const table = (out('tuneTable') || {}).value.trim();
        flow.chosen.table = table;
        if (!table) return toast('Name the table to analyse.', 'bad');
        try {
          const rows = await fetchTextRows();
          const result = await api('/api/tune/log-suggestions', {
            method: 'POST',
            body: {
              session_id: status.session_id, table, rows,
              x_channel: ((out('tuneLogX') || {}).value || '').trim(),
              y_channel: ((out('tuneLogY') || {}).value || '').trim(),
              measured_afr_channel: ((out('tuneLogAfr') || {}).value || '').trim(),
              target_afr_channel: ((out('tuneLogTarget') || {}).value || '').trim(),
              min_samples: 10,
              ...(() => {
                const extra = {};
                const unit = (out('tuneLogUnit') || {}).value || 'afr';
                if (unit === 'lambda') {
                  extra.afr_unit = 'lambda';
                  extra.stoich_afr = Number((out('tuneLogStoich') || {}).value || 14.7);
                }
                const bin = (out('tuneLogBinning') || {}).value || 'nearest';
                if (bin === 'bilinear') extra.binning_mode = 'bilinear';
                const alt = ((out('tuneLogTargetAlt') || {}).value || '').trim();
                if (!((out('tuneLogTarget') || {}).value || '').trim() && alt) {
                  const num = Number(alt);
                  if (Number.isFinite(num) && /^[+-]?\d+(\.\d+)?$/.test(alt)) {
                    extra.target_afr_constant = num;
                  } else {
                    extra.target_afr_table = alt;
                  }
                }
                return extra;
              })(),
            },
          });
          flow.suggestions = result;
          flow.accepted = [];
          drawSuggestions(status);
        } catch (err) {
          out('tuneSuggestions').innerHTML = fail(err);
        }
      };
    }
  }

  /** Read a log into row objects. JSON array or headed CSV, nothing else. */
  async function fetchTextRows() {
    // The page cannot open a local file by path, and must not pretend to: the
    // operator picks it with the file input the panel adds for CSV/JSON logs.
    const input = out('tuneLogFile');
    if (!input || !input.files || !input.files.length) {
      throw new Error('choose the log file with the file picker first - the browser cannot read a path on its own');
    }
    const file = input.files[0];
    if (/\.mlg$/i.test(file.name || '')) {
      if (!window.gobMlg || !window.gobMlg.parseMlg || !window.gobMlg.mlgToTable) {
        throw new Error('MLG decoder is unavailable in this view');
      }
      const u8 = new Uint8Array(await file.arrayBuffer());
      const mlg = window.gobMlg.parseMlg(u8, { maxRecords: 200001 });
      const tbl = window.gobMlg.mlgToTable(mlg, { maxRows: 200000 });
      if (!tbl.rows.length) throw new Error('MLG log contains no data records');
      return tbl.rows;
    }
    const text = await file.text();
    const trimmed = text.replace(/^\uFEFF/, '').trim();
    if (trimmed.startsWith('[')) {
      const rows = JSON.parse(trimmed);
      if (!Array.isArray(rows)) throw new Error('the JSON log must be a list of row objects');
      return rows;
    }
    if (typeof window.parseMapLogCsv === 'function') {
      return window.parseMapLogCsv(text).rows;
    }
    const lines = trimmed.split(/\r?\n/).filter((line) => line.trim());
    if (lines.length < 2) throw new Error('the CSV log needs a header and at least one row');
    const header = lines[0].split(',').map((name) => name.trim());
    return lines.slice(1).map((line) => {
      const cells = line.split(',');
      const row = {};
      header.forEach((name, index) => {
        const raw = (cells[index] ?? '').trim();
        const numeric = Number(raw);
        row[name] = raw !== '' && Number.isFinite(numeric) ? numeric : raw;
      });
      return row;
    });
  }

  function drawSuggestions(status) {
    const host = out('tuneSuggestions');
    if (!host) return;
    const summary = TuneWorkflow.summariseSuggestions(flow.suggestions);
    host.innerHTML = `<p class="small">${esc(summary.text)}</p>`
      + (summary.offered.length
        ? '<table><thead><tr><th></th><th>Cell</th><th>X</th><th>Y</th>'
          + '<th>Correction</th><th>Samples</th><th>New value</th></tr></thead><tbody>'
          + summary.offered.map((candidate) => (
            `<tr class="tune-suggest-row" data-cell="${esc(candidate._cell)}">`
            + `<td><input type="checkbox" class="tune-accept" value="${esc(candidate._cell)}"></td>`
            + `<td>${esc(candidate._cell)}</td><td>${esc(candidate._x)}</td>`
            + `<td>${esc(candidate._y)}</td>`
            + `<td>${esc(candidate._correction_percent.toFixed(2))}%</td>`
            + `<td>${esc(String(candidate._samples))}</td>`
            + `<td>${esc(String(candidate.value))}</td></tr>`
          )).join('')
          + '</tbody></table>'
          + '<div class="toolbar"><button type="button" class="btn primary" id="tuneAcceptBtn">'
          + 'Stage the ticked cells</button></div>'
        : '');
    const accept = out('tuneAcceptBtn');
    if (accept) {
      accept.onclick = async () => {
        const ticked = Array.from(document.querySelectorAll('.tune-accept:checked'))
          .map((node) => node.value);
        if (!ticked.length) return toast('Tick at least one cell.', 'bad');
        const changes = TuneWorkflow.acceptedChanges(flow.suggestions.candidates, ticked);
        try {
          const result = await api('/api/tune/edits', {
            method: 'POST', body: { session_id: status.session_id, changes },
          });
          flow.accepted = ticked;
          await refresh(result.status);
        } catch (err) { host.insertAdjacentHTML('beforeend', fail(err)); }
      };
    }
  }

  function drawReview(status, target) {
    const host = target || out('tuneReviewBlock');
    if (!host || !status.review) return;
    const review = status.review;
    host.innerHTML = '<div class="gate-card warn">'
      + `<p class="small">Plan ${esc(String(review.plan_sha256).slice(0, 16))} &middot; `
      + `source ${esc(String(review.source.sha256).slice(0, 16))} &middot; `
      + `output ${esc(String(review.output_sha256).slice(0, 16))}</p></div>`
      + '<table><thead><tr><th>Table</th><th>Cell</th><th>Before</th><th>After</th>'
      + '<th>Quantised</th></tr></thead><tbody>'
      + (review.changes || []).map((change) => `<tr><td>${esc(change.title || change.id)}</td>`
        + `<td>${esc(change.row + ':' + change.col)}</td>`
        + `<td>${esc(String(change.before))}</td><td>${esc(String(change.after))}</td>`
        + `<td>${change.quantized ? 'yes' : 'no'}</td></tr>`).join('')
      + '</tbody></table>';
  }

  function drawFinalize(status) {
    const host = out('tuneStepBody');
    const view = TuneWorkflow.describe(status);
    host.innerHTML = '<h3>4. Build</h3>'
      + '<p class="muted small">This writes a <b>new file on this machine</b> and a manifest '
      + 'recording the source, definition, plan and output hashes. It does not write to an ECU, '
      + 'and a verified checksum is a fact about the file, not the motorcycle\'s acceptance.</p>'
      + '<h4>Review this exact plan</h4>'
      + '<div id="tuneReviewBlock"></div>'
      + '<p class="muted small">Every changed cell, the value it had and the value that will be '
      + 'written. "Quantised" means the requested value was rounded to the step this definition '
      + 'can store.</p>'
      + '<p class="small">Repeat the acknowledgement exactly:</p>'
      + `<p class="small"><code>${esc(view.acknowledgement)}</code></p>`
      + '<div class="toolbar"><input type="text" id="tuneAck" placeholder="type it">'
      + '<label class="inline"><input type="checkbox" id="tuneRepair"> also write the '
      + 'checksum-repaired copy</label>'
      + '<label class="inline"><input type="checkbox" id="tuneMeasured"> I measured this '
      + 'change on the machine</label>'
      + '<button type="button" class="btn primary" id="tuneBuildBtn">Build the tune file</button>'
      + '</div>';
    drawReview(status);
    const button = out('tuneBuildBtn');
    if (button) {
      button.onclick = async () => {
        const typed = (out('tuneAck') || {}).value;
        if (!TuneWorkflow.acknowledgementAccepted(typed, view.acknowledgement)) {
          return toast('That is not the exact acknowledgement; copy it from the line above.', 'bad');
        }
        try {
          const result = await api('/api/tune/finalize', {
            method: 'POST',
            body: {
              session_id: status.session_id,
              acknowledgement: typed,
              expected_plan_sha256: (status.review || {}).plan_sha256,
              apply_checksum_repair: Boolean((out('tuneRepair') || {}).checked),
              measured: Boolean((out('tuneMeasured') || {}).checked),
              recommendation: {
                mode: flow.suggestions ? 'afr-log' : 'operator',
                title: flow.suggestions ? 'Offline wideband log' : 'Operator edit',
                rationale: flow.suggestions
                  ? `Accepted ${flow.accepted.length} cell(s) from the reviewed log proposals.`
                  : 'Typed in the guided workflow, reviewed by hash before the build.',
              },
            },
          });
          flow.lastChecksum = result.checksum || null;
          flow.lastChecklist = result.checklist || null;
          flow.lastChecklistFiles = result.checklist_files || null;
          await refresh(result.status);
          toast(`Built ${result.path}`, 'ok');
        } catch (err) { host.insertAdjacentHTML('beforeend', fail(err)); }
      };
    }
  }

  function drawBuilt(status) {
    const host = out('tuneStepBody');
    const built = status.built || {};
    const checksum = flow.lastChecksum || null;
    host.innerHTML = '<h3>5. Built</h3>'
      + '<div class="gate-card ok"><h4>New file written</h4>'
      + `<p class="small">${esc(built.path || '')}</p>`
      + `<p class="small">plan ${esc(String(built.plan_sha256 || '').slice(0, 16))} &middot; `
      + `output ${esc(String(built.output_sha256 || '').slice(0, 16))}`
      + (checksum ? ` &middot; checksum ${esc(checksum.status)}` : '')
      + '</p></div>'
      + '<p class="muted small">Nothing was written to a motorcycle. Verify this file fits your '
      + 'ECU and configuration independently; a checksum that matches is a fact about the file, '
      + 'not the ECU\'s acceptance, a signature, or permission to flash.</p>'
      + checklistBlock(flow.lastChecklist)
      + '<div class="toolbar"><button type="button" class="btn" id="tuneAnotherBtn">'
      + 'Start another session</button></div>';
    const again = out('tuneAnotherBtn');
    if (again) {
      again.onclick = () => {
        flow.status = null;
        flow.suggestions = null;
        flow.accepted = [];
        flow.lastChecksum = null;
        flow.lastChecklist = null;
        flow.lastChecklistFiles = null;
        draw(null);
      };
    }
  }

  /** The checklist that was written beside the package, item by item. */
  function checklistBlock(checklist) {
    if (!checklist || !Array.isArray(checklist.items)) return '';
    const summary = checklist.summary || {};
    const files = flow.lastChecklistFiles || {};
    return '<h4>Review checklist</h4>'
      + `<p class="small">${esc(String(summary.verified ?? 0))} of `
      + `${esc(String(summary.total ?? checklist.items.length))} verified. Written beside the `
      + `tune as <code>${esc(String(files.json || '').split('/').pop())}</code> and `
      + `<code>${esc(String(files.markdown || '').split('/').pop())}</code>.</p>`
      + '<table><thead><tr><th></th><th>Item</th><th>Note</th></tr></thead><tbody>'
      + checklist.items.map((item) => (
        // Words, not check glyphs: the packaged browser fonts carry "·" and
        // "→" but not U+2713/U+2610, and a mark that renders as nothing makes a
        // verified row look identical to an open one.
        `<tr><td class="tune-mark ${item.status === 'verified' ? 'ok' : 'open'}">`
        + `${item.status === 'verified' ? 'OK' : 'open'}</td>`
        + `<td>${esc(item.ask)}</td><td>${esc(item.note || '')}</td></tr>`
      )).join('')
      + '</tbody></table>';
  }

  function draw(status) {
    drawStepper(status);
    const view = TuneWorkflow.describe(status);
    // The built card states the path and hashes itself; repeating it below is
    // two places to keep in step.
    drawNotes(view, status && status.built ? ['built'] : []);
    if (!status) { drawStart(); return; }
    if (status.built) { drawBuilt(status); return; }
    if (view.next === 'definition' || !status.definition) { drawDefinition(status); return; }
    if (!status.source) { drawSource(status); return; }
    if (!status.review) { drawEdits(status); return; }
    if (view.next === 'finalize') { drawFinalize(status); return; }
    drawEdits(status);
  }

  async function refresh(status) {
    if (status) flow.status = status;
    draw(flow.status);
  }

  async function boot() {
    if (!out('tuneWorkflowCard')) return;
    try {
      flow.readiness = await api('/api/tune/readiness');
    } catch (err) {
      out('tuneReadinessOut').innerHTML = `<p class="small">Readiness unavailable: ${esc(err.message)}</p>`;
      flow.readiness = { makes: [], summary: {} };
    }
    drawReadiness();
    // Draw the empty stepper too: the five steps are the panel's explanation of
    // what a session will ask for, and they belong on screen before one exists.
    draw(flow.status);
  }

  return { boot, refresh, _state: state };
})();

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => tuneFlow.boot());
} else {
  tuneFlow.boot();
}
