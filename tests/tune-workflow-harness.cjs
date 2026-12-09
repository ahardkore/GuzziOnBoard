/*
 * Runs `web/tune-workflow.js` in Node and prints the answers the panel draws,
 * so `tests/test_tune_workflow_ui.py` can pin the rules without a browser.
 *
 * The module has no DOM dependency on purpose: the page and this harness have
 * to agree about what is offered next, and a page-only test could not reach the
 * "hand-edited payload tries to unlock a later step" case at all.
 */
const TuneWorkflow = require('../web/tune-workflow.js');

const review = {
  plan_sha256: 'a'.repeat(64),
  source: { sha256: 'b'.repeat(64) },
  output_sha256: 'c'.repeat(64),
  changes: [
    { row: 1, col: 2, before: -2.9, after: -3.1, quantized: true },
    { row: 1, col: 3, before: 1.0, after: 1.06, quantized: false },
  ],
  warnings: ['no checksum declared'],
};

const sessions = {
  none: null,
  started: {
    session_id: 's1', make: 'Moto Guzzi', profile: '7sm',
    completed: [], next_step: 'definition', changes: 0,
  },
  source_done: {
    session_id: 's1', make: 'Moto Guzzi', profile: '7sm',
    completed: ['definition', 'source'], next_step: 'edits', changes: 0,
  },
  review_done: {
    session_id: 's1', make: 'Moto Guzzi', profile: '7sm',
    completed: ['definition', 'source', 'edits', 'review'],
    next_step: 'finalize', review,
  },
  built: {
    session_id: 's1', make: 'Moto Guzzi', profile: '7sm',
    completed: ['definition', 'source', 'edits', 'review', 'finalize'],
    next_step: null, review,
    built: { path: '/tmp/tune.bin', output_sha256: 'd'.repeat(64) },
  },
  // A payload that claims a later step without the earlier ones. The server
  // would refuse every call in this state; the panel must not light up either.
  lying: {
    session_id: 's1', make: 'Moto Guzzi', profile: '7sm',
    completed: ['review'], next_step: 'finalize', review,
  },
};

const described = {};
Object.keys(sessions).forEach((key) => {
  const view = TuneWorkflow.describe(sessions[key]);
  described[key] = {
    next: view.next,
    canStart: view.canStart,
    canBuild: view.canBuild,
    states: view.steps.map((step) => step.state),
    notes: view.notes,
  };
});

const acks = [
  ['I understand modified maps can damage the engine and accept responsibility', true],
  ['  I understand modified maps can damage the engine and accept responsibility  ', true],
  ['I understand modified maps can damage the engine', false],
  ['I understand modified maps can damage the engine and accept responsibility.', false],
  ['', false],
].map(([typed, expected]) => ({ typed, expected, accepted: TuneWorkflow.acknowledgementAccepted(typed) }));

const candidate = (cell, value) => ({
  kind: 'table', id: '0x6768', row: Number(cell.split(':')[0]),
  col: Number(cell.split(':')[1]), expected_raw: -29, value, _cell: cell,
  _x: 500, _y: 10000, _correction_percent: 6, _samples: 40,
});

const suggestions = {
  lean: TuneWorkflow.summariseSuggestions({
    rows_used: 160,
    candidates: [candidate('1:2', -3.074)],
    cells: [
      { row: 1, col: 1, offerable: false },
      { row: 1, col: 2, offerable: true },
      { row: 2, col: 2, offerable: false },
    ],
  }),
  empty: TuneWorkflow.summariseSuggestions({
    rows_used: 0, candidates: [], cells: [],
  }),
  missing: TuneWorkflow.summariseSuggestions(null),
};

const accepted = TuneWorkflow.acceptedChanges(
  [candidate('1:2', -3.074), candidate('1:3', 1.06)],
  ['1:3', '9:9'],
);

const readiness = TuneWorkflow.readinessRows({
  makes: [
    { make: 'Moto Guzzi', model_count: 76, tunable_now: true, profiles: [
      { profile: '7sm', definitions: [{}], first_blocker: { stage: 'flash' } },
      { profile: '11mp', definitions: [], first_blocker: { stage: 'definition' } },
    ] },
    { make: 'Harley-Davidson', model_count: 170, tunable_now: false, profiles: [
      { profile: 'harley_delphi_can_uds', definitions: [], first_blocker: { stage: 'definition' } },
    ] },
  ],
});

process.stdout.write(JSON.stringify({ described, acks, suggestions, accepted, readiness }, null, 2));
