/* Shared calculation core for the standalone HTML report.
 *
 * Pure functions only (no DOM) so the exact same file is
 *   (a) inlined into every exported report, and
 *   (b) loaded by node in tests/test_js_parity.py to prove parity with the Python engine.
 *
 * Per-row normalisation (stage category, qualified flag, CAD / Security / OEM amounts,
 * year and quarter) is done by the validated Python engine BEFORE serialisation.
 * This file only aggregates, filters, groups and derives target figures.
 * All sums are done in integer cents so results match Python's Decimal arithmetic.
 */
(function (root) {
  'use strict';

  var QUARTERS = ['Q1', 'Q2', 'Q3', 'Q4'];

  function cents(x) { return Math.round(x * 100); }
  function fromCents(c) { return c / 100; }
  function round2(x) { return Math.round(x * 100) / 100; }
  /* a / b rounded half-up to 2 decimals using integer arithmetic only (matches Python's Decimal ROUND_HALF_UP;
   * avoids float artefacts such as 246.465 * 100 -> 24646.499999999996). a and b are integers, b > 0. */
  function ratio2(a, b, scale) { return Math.floor(a * 100 * scale / b + 0.5) / 100; }

  function esc(v) {
    return String(v === null || v === undefined ? '' : v)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /* Amount of a row for the selected basis: 'tot' (Total opportunity) or 'sec' (Security only).
   * null means unavailable; it is never treated as zero and never replaced by the other basis. */
  function amountOf(row, basis) {
    var v = basis === 'sec' ? row.sec : row.t;
    return (v === null || v === undefined) ? null : v;
  }

  function rowsForView(rows, viewId, teamId) {
    if (viewId === teamId) return rows.slice();
    return rows.filter(function (r) { return r.e.indexOf(viewId) >= 0; });
  }

  /* sel: {q:Set, c:Set, s:Set, o:Set}; an empty set means "no restriction". */
  function applyFilters(rows, sel) {
    return rows.filter(function (r) {
      return (!sel.q.size || sel.q.has(r.q)) && (!sel.c.size || sel.c.has(r.ai)) &&
             (!sel.s.size || sel.s.has(r.s)) && (!sel.o.size || sel.o.has(r.o));
    });
  }

  function sumAmounts(rows, basis) {
    var total = 0, missing = 0;
    rows.forEach(function (r) {
      var a = amountOf(r, basis);
      if (a === null) missing += 1; else total += cents(a);
    });
    return { total: fromCents(total), missing: missing };
  }

  function sumCat(rows, basis, cat, qualifiedOnly) {
    var total = 0;
    rows.forEach(function (r) {
      if (r.sc !== cat) return;
      if (qualifiedOnly && !r.ql) return;
      var a = amountOf(r, basis);
      if (a !== null) total += cents(a);
    });
    return fromCents(total);
  }

  function metrics(rows, basis) {
    var accounts = {};
    rows.forEach(function (r) { accounts[r.ai] = true; });
    var won = rows.filter(function (r) { return r.sc === 'won'; }).length;
    var lost = rows.filter(function (r) { return r.sc === 'lost'; }).length;
    return {
      count: rows.length,
      accounts: Object.keys(accounts).length,
      open: sumCat(rows, basis, 'open', false),
      qualified: sumCat(rows, basis, 'open', true),
      won: sumCat(rows, basis, 'won', false),
      lost: sumCat(rows, basis, 'lost', false),
      winRate: (won + lost) === 0 ? null : ratio2(won, won + lost, 100)
    };
  }

  function attainment(open, target) {
    if (target === null || target === undefined || target <= 0) return null;
    return ratio2(cents(open), cents(target), 100);
  }
  function gap(open, target) {
    if (target === null || target === undefined) return null;
    return fromCents(cents(target) - cents(open));
  }

  function yearRows(rows, year) { return rows.filter(function (r) { return r.y === year; }); }

  /* tg: {annualTarget, annualQuota, quarterly:{Q1:number|null,...}} for the selected view. */
  function annual(rows, basis, planYear, tg) {
    var yr = yearRows(rows, planYear);
    var m = metrics(yr, basis);
    var t = tg ? tg.annualTarget : null;
    var quota = tg ? tg.annualQuota : null;
    var incomplete = tg && tg.isIncomplete === true;
    m.target = (t === undefined) ? null : t;
    m.attainment = incomplete ? null : attainment(m.open, m.target);
    m.gap = incomplete ? null : gap(m.open, m.target);
    m.coverage = (quota === null || quota === undefined || quota <= 0) ? null : ratio2(cents(m.open), cents(quota), 1);
    m.closedWonProxy = (quota === null || quota === undefined || quota <= 0) ? null : ratio2(cents(m.won), cents(quota), 100);
    return m;
  }

  function quarterly(rows, basis, planYear, tg) {
    var yr = yearRows(rows, planYear);
    var incomplete = tg && tg.isIncomplete === true;
    return QUARTERS.map(function (q) {
      var qr = yr.filter(function (r) { return r.qn === q; });
      var m = metrics(qr, basis);
      var t = tg && tg.quarterly ? tg.quarterly[q] : null;
      m.quarter = q;
      m.target = (t === undefined) ? null : t;
      m.attainment = incomplete ? null : attainment(m.open, m.target);
      m.gap = incomplete ? null : gap(m.open, m.target);
      return m;
    });
  }

  function groupSum(rows, keyFn, basis) {
    var acc = {}, order = [];
    rows.forEach(function (r) {
      var k = keyFn(r);
      if (k === null || k === undefined || k === '') return;
      var a = amountOf(r, basis);
      if (a === null) return;
      if (!(k in acc)) { acc[k] = 0; order.push(k); }
      acc[k] += cents(a);
    });
    return order.map(function (k) { return [k, fromCents(acc[k])]; })
                .filter(function (kv) { return kv[1] !== 0; });
  }

  /* Qualified, open deals per quarter for the Plan to Make Plan tables. */
  function planDeals(rows, basis, planYear, q) {
    return yearRows(rows, planYear)
      .filter(function (r) { return r.qn === q && r.sc === 'open' && r.ql; })
      .filter(function (r) { var a = amountOf(r, basis); return a !== null && a !== 0; })
      .sort(function (a, b) { return amountOf(b, basis) - amountOf(a, basis); });
  }

  var api = {
    QUARTERS: QUARTERS, cents: cents, fromCents: fromCents, round2: round2, ratio2: ratio2, esc: esc,
    amountOf: amountOf, rowsForView: rowsForView, applyFilters: applyFilters,
    sumAmounts: sumAmounts, sumCat: sumCat, metrics: metrics, attainment: attainment, gap: gap,
    annual: annual, quarterly: quarterly, groupSum: groupSum, planDeals: planDeals, yearRows: yearRows
  };
  root.SalesCore = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
