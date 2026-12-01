/*
 * Runs `web/axis-weights.js` in Node and prints what it answers for a list of
 * axis/value pairs, so `tests/test_axis_weights.py` can check the statuses.
 *
 * The module has no DOM dependency by design: the live trace needs the same
 * answer the tests do, and a page-only test could not reach the non-numeric
 * and unordered cases without a definition built to fail.
 */
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const AxisWeights = require('../web/axis-weights.js');

const cases = [
  // label list, live value
  [[0, 100, 200], 100],
  [[0, 100, 200], 150],
  [[0, 100, 200], 0],
  [[0, 100, 200], 200],
  [[0, 100, 200], 250],
  [[0, 100, 200], -5],
  [[200, 100, 0], 150],
  [[0, 200, 100], 150],
  [['0', 'A', 'F'], 1],
  [['', '10'], 5],
  [['0x10', '0x20'], 16],
  [[], 0],
  [[5], 5],
  [[5], 6],
  [[5, 5], 5],
  [[0, 0, 100], 50],
  [[0, 1], 0.5],
  [[-20, -10], -15],
];

const results = cases.map(([labels, value]) => {
  const answer = AxisWeights.of(labels, value);
  const weights = answer.parts.map((part) => part.weight);
  return {
    labels,
    value,
    status: answer.status,
    parts: answer.parts,
    detail: answer.detail,
    weightSum: weights.reduce((total, weight) => total + weight, 0),
    minWeight: weights.length ? Math.min(...weights) : 0,
  };
});

process.stdout.write(JSON.stringify(results, null, 2));
