/* EnergyOne frontend computation utilities.
 * Fast client-side calculations are for responsive UX only. Backend validation and
 * recalculation remain authoritative before persistence/posting.
 */
(function (global) {
  'use strict';
  const finite = (value, fallback = 0) => {
    if (value === null || value === undefined || value === '') return fallback;
    const n = Number(value);
    return Number.isFinite(n) ? n : fallback;
  };
  const round = (value, precision = 2) => {
    const p = Math.max(0, Math.min(12, Math.trunc(finite(precision, 2))));
    const n = finite(value, NaN);
    if (!Number.isFinite(n)) return null;
    const factor = 10 ** p;
    return Math.round((n + Number.EPSILON) * factor) / factor;
  };
  const sum = values => (Array.isArray(values) ? values : []).reduce((a, b) => a + finite(b), 0);
  const average = values => {
    const list = (Array.isArray(values) ? values : []).filter(v => v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v)));
    return list.length ? sum(list) / list.length : null;
  };
  const multiply = (a, b, precision = 6) => round(finite(a) * finite(b), precision);
  const add = (a, b, precision = 6) => round(finite(a) + finite(b), precision);
  const subtract = (a, b, precision = 6) => round(finite(a) - finite(b), precision);
  const divide = (a, b, precision = 6) => finite(b) === 0 ? null : round(finite(a) / finite(b), precision);
  const percent = (part, whole, precision = 4) => finite(whole) === 0 ? null : round((finite(part) / finite(whole)) * 100, precision);
  const percentageOf = (base, rate, precision = 6) => round(finite(base) * finite(rate) / 100, precision);
  const variance = (actual, target, precision = 6) => round(finite(actual) - finite(target), precision);
  const variancePercent = (actual, target, precision = 4) => finite(target) === 0 ? null : round(((finite(actual) - finite(target)) / Math.abs(finite(target))) * 100, precision);
  const min = values => (Array.isArray(values) && values.length) ? Math.min(...values.map(v => finite(v))) : null;
  const max = values => (Array.isArray(values) && values.length) ? Math.max(...values.map(v => finite(v))) : null;
  const clamp = (value, lower, upper) => Math.min(finite(upper), Math.max(finite(lower), finite(value)));
  const dateDiffDays = (start, end) => {
    if (!start || !end) return null;
    const a = Date.parse(start), b = Date.parse(end);
    if (!Number.isFinite(a) || !Number.isFinite(b)) return null;
    return Math.round((b - a) / 86400000);
  };
  const meterVolume = (opening, closing, testVolume = 0, precision = 3) => {
    const start = finite(opening), end = finite(closing), test = finite(testVolume);
    if (start < 0 || end < 0 || test < 0 || end < start || test > (end - start)) return null;
    return round(end - start - test, precision);
  };
  const meterMovement = (previous, current, rollover = 0, adjustment = 0, precision = 3) => {
    const start = finite(previous), end = finite(current), roll = finite(rollover), adj = finite(adjustment);
    if (start < 0 || end < 0 || adj < 0) return null;
    let movement = end - start;
    if (movement < 0) {
      if (roll <= 0 || start > roll) return null;
      movement = (roll - start) + end;
    }
    const net = movement - adj;
    if (net < 0) return null;
    return {movement: round(movement, precision), net: round(net, precision)};
  };
  const loadingVolume = (start, end, precision = 3) => {
    const a = finite(start), b = finite(end);
    if (a < 0 || b < a) return null;
    return round(b - a, precision);
  };
  const evaluate = (operation, args = {}, precision) => {
    switch (operation) {
      case 'sum': return round(sum(args.values), precision ?? 6);
      case 'average': return round(average(args.values), precision ?? 6);
      case 'add': return add(args.a, args.b, precision ?? 6);
      case 'subtract': return subtract(args.a, args.b, precision ?? 6);
      case 'multiply': return multiply(args.a, args.b, precision ?? 6);
      case 'divide': return divide(args.a, args.b, precision ?? 6);
      case 'percent': return percent(args.part, args.whole, precision ?? 4);
      case 'percentage_of': return percentageOf(args.base, args.rate, precision ?? 6);
      case 'variance': return variance(args.actual, args.target, precision ?? 6);
      case 'variance_percent': return variancePercent(args.actual, args.target, precision ?? 4);
      case 'min': return min(args.values);
      case 'max': return max(args.values);
      case 'clamp': return clamp(args.value, args.lower, args.upper);
      case 'date_diff_days': return dateDiffDays(args.start, args.end);
      case 'meter_volume': return meterVolume(args.opening, args.closing, args.test_volume, precision ?? 3);
      case 'meter_movement': return meterMovement(args.previous, args.current, args.rollover, args.adjustment, precision ?? 3);
      case 'loading_volume': return loadingVolume(args.start, args.end, precision ?? 3);
      default: throw new Error(`Unsupported EnergyOne computation operation: ${operation}`);
    }
  };
  const api = Object.freeze({finite, round, sum, average, add, subtract, multiply, divide, percent, percentageOf,
    variance, variancePercent, min, max, clamp, dateDiffDays, meterVolume, meterMovement, loadingVolume, evaluate});
  global.EnergyOneCalculations = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
