// Runs the exact report_core.js that ships inside exported reports against rows/cases supplied on stdin,
// and prints the results as JSON so tests/test_js_parity.py can compare them with the Python engine.
const fs = require('fs');
const path = require('path');
const core = require(path.resolve(__dirname, '../../dashboard/report_core.js'));

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = [];
for (const c of input.cases) {
  const sel = { q: new Set(c.filters.q), c: new Set(c.filters.c), s: new Set(c.filters.s), o: new Set(c.filters.o) };
  const scope = core.rowsForView(input.rows, c.view, input.teamId);
  const filtered = core.applyFilters(scope, sel);
  const tg = c.target;
  out.push({
    key: c.key,
    scopeCount: scope.length,
    annual: core.annual(scope, c.basis, input.planYear, tg),
    quarterly: core.quarterly(scope, c.basis, input.planYear, tg),
    filtered: core.metrics(filtered, c.basis),
    filteredIds: filtered.map(r => r.id),
    sum: core.sumAmounts(filtered, c.basis),
    groups: {
      quarter: core.groupSum(filtered, r => r.q, c.basis),
      stage: core.groupSum(filtered, r => r.s || '(no stage)', c.basis),
      owner: core.groupSum(filtered, r => r.o || '(no owner)', c.basis),
      month: core.groupSum(filtered, r => r.m, c.basis),
      account: core.groupSum(filtered, r => r.a, c.basis),
    },
    plan: input.planYear ? core.QUARTERS.map(q => core.planDeals(scope, c.basis, input.planYear, q).map(r => ({
      id: r.id, amount: core.amountOf(r, c.basis), oem: r.oem
    }))) : [],
  });
}
process.stdout.write(JSON.stringify({ results: out, esc: core.esc(input.escProbe || '') }));
