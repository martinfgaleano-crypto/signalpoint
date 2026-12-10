/* SignalPoint: "the same amount every month, in the past". Pure math (no page, no network).
   Used by invertir-cada-mes.html and tools/calc_selftest.cjs. It shows what happened, never a forecast. */
(function (root) {
  "use strict";
  /* points: [["YYYY-MM-DD", price], ...] sorted by date. Buys `amount` at the first price of each month from `start` on,
     and values everything at the last price. worst: the lowest (value - money put in) right after a monthly buy, and its date. */
  function monthlyBuys(points, start, amount) {
    var units = 0, put = 0, months = 0, worst = 0, worstDate = null, seen = {};
    for (var i = 0; i < points.length; i++) {
      var d = points[i][0], p = points[i][1], ym = d.slice(0, 7);
      if (d < start || !(p > 0) || seen[ym]) continue;
      seen[ym] = 1; units += amount / p; put += amount; months++;
      var gap = units * p - put;
      if (gap < worst) { worst = gap; worstDate = d; }
    }
    var last = points.length ? points[points.length - 1] : null, value = last ? units * last[1] : 0;
    return { months: months, put: put, value: value, gain: value - put, worst: worst, worstDate: worstDate, lastDate: last ? last[0] : null };
  }
  /* Two dated series -> their product on the first series' dates, using the latest second-series value on or before each date
     (e.g. S&P 500 points x TRM = the S&P 500 in pesos). */
  function times(a, b) {
    var out = [], j = -1;
    for (var i = 0; i < a.length; i++) {
      while (j + 1 < b.length && b[j + 1][0] <= a[i][0]) j++;
      if (j >= 0 && a[i][1] > 0 && b[j][1] > 0) out.push([a[i][0], a[i][1] * b[j][1]]);
    }
    return out;
  }
  var api = { monthlyBuys: monthlyBuys, times: times };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SPPast = api;
})(this);
