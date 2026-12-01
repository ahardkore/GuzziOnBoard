/*
 * Bilinear position of a live value on one table axis.
 *
 * The live trace highlights the nearest cell and shows weights on the cells
 * around it. Three different things can stop that from happening, and the
 * reader needs to know which:
 *
 *   non-numeric  the definition's axis labels are not numbers (a static
 *                LABEL axis, a placeholder, an empty label), so no fraction
 *                between two breakpoints can be computed;
 *   outside      the labels are numbers but the live value is past the end of
 *                the axis;
 *   unordered    the labels are numbers but not monotonic, so no bracketing
 *                pair exists.
 *
 * Reporting all three as "outside the axes" told a user who had already mapped
 * both channels to map them again. This module answers with a status instead
 * of `null`, so each case can be named.
 *
 * The offline log analyzer (guzzionboard/map_analysis.py) already refuses a
 * definition whose axes are not numeric or repeat a breakpoint, because it can
 * reject the request. The page cannot refuse a definition it is already
 * displaying, so duplicates resolve to the first matching cell instead.
 *
 * Original to GuzziOnBoard (not derived from Atlas's interpolation code, which
 * is AGPL and lives in atlas-interpolation.js).
 * SPDX-License-Identifier: AGPL-3.0-only
 */
'use strict';

const AxisWeights = Object.freeze({
  //: Labels closer than this count as the same breakpoint.
  EPSILON: 1e-12,

  /**
   * Position of `target` on one axis.
   *
   * @param {Array<string|number>} values axis labels, in table order
   * @param {number} target live value in the axis' own units
   * @returns {{status: string, parts: Array<{index: number, weight: number}>,
   *            detail: string}} `parts` is empty unless the status is
   *   `exact` or `between`; weights always sum to 1 for those.
   */
  of(values, target) {
    const labels = Array.isArray(values) ? values : [];
    const numeric = labels.map((value) => {
      if (typeof value === 'number') return Number.isFinite(value) ? value : NaN;
      if (typeof value !== 'string' || !value.trim()) return NaN;
      // Number('') is 0 and Number('0x10') is 16; both would be invented
      // breakpoints, so only plain decimals are accepted.
      const text = value.trim();
      if (!/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(text)) return NaN;
      return Number(text);
    });
    const bad = numeric.findIndex((value) => !Number.isFinite(value));
    if (bad >= 0) {
      return {
        status: 'non-numeric', parts: [],
        detail: `axis label ${JSON.stringify(String(labels[bad]))} is not a number`,
      };
    }
    if (!numeric.length) {
      return { status: 'non-numeric', parts: [], detail: 'axis has no labels' };
    }
    const point = Number(target);
    if (!Number.isFinite(point)) {
      return { status: 'non-numeric', parts: [], detail: 'live value is not a number' };
    }
    const low = Math.min(...numeric);
    const high = Math.max(...numeric);
    if (point < low - this.EPSILON || point > high + this.EPSILON) {
      return {
        status: 'outside', parts: [],
        detail: `value ${point} is outside the axis range ${low}..${high}`,
      };
    }
    const exact = numeric.findIndex(
      (value) => Math.abs(value - point) <= this.EPSILON);
    if (exact >= 0) return { status: 'exact', parts: [{ index: exact, weight: 1 }], detail: '' };
    // Interpolation assumes the breakpoints run one way. Check that before
    // looking for a bracketing pair: on a jumping axis almost any pair will
    // "bracket" the value, and picking one would be an invented answer.
    const direction = Math.sign(numeric[numeric.length - 1] - numeric[0]);
    const monotonic = direction !== 0 && numeric.every((value, index) => index === 0
      || (value - numeric[index - 1]) * direction >= 0);
    if (!monotonic) {
      return {
        status: 'unordered', parts: [],
        detail: direction === 0
          ? 'axis labels are all equal, so no breakpoints bracket the value'
          : 'axis labels are not monotonic, so no bracketing breakpoints exist',
      };
    }
    for (let index = 0; index < numeric.length - 1; index += 1) {
      const first = numeric[index];
      const second = numeric[index + 1];
      const between = (point >= first && point <= second)
        || (point >= second && point <= first);
      if (!between) continue;
      const span = second - first;
      if (Math.abs(span) <= this.EPSILON) {
        // Duplicate breakpoints cannot bracket anything; treat the first one
        // as the cell rather than dividing by zero.
        return { status: 'exact', parts: [{ index, weight: 1 }], detail: '' };
      }
      const ratio = (point - first) / span;
      return {
        status: 'between',
        parts: [{ index, weight: 1 - ratio }, { index: index + 1, weight: ratio }],
        detail: '',
      };
    }
    // Unreachable for a monotonic axis inside its own range.
    return {
      status: 'unordered', parts: [],
      detail: 'no bracketing breakpoints were found',
    };
  },
});

if (typeof module !== 'undefined' && module.exports) module.exports = AxisWeights;
