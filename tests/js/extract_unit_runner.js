// Generic dispatcher so pytest can unit-test the pure functions of the extension scripts under node.
// stdin : { "calls": [ { "module": "scope" | "extract", "fn": "name", "args": [...] } ] }
// stdout: { "results": [ { "value": ... } | { "error": "message" } ] }   (promises are awaited)
const fs = require('fs');
const path = require('path');
const ext = path.resolve(__dirname, '../../extension');
const modules = {
  scope: require(path.join(ext, 'collection_scope.js')),
  extract: require(path.join(ext, 'opportunity_extract.js')),
  match: require(path.join(ext, 'employee_match.js')),
  team: require(path.join(ext, 'opportunity_team_extract.js')),
  cadence: require(path.join(ext, 'cadence_collect.js')),
  popup: require(path.join(ext, 'popup_state.js')),
  collector: require(path.join(ext, 'collector_execution.js')),
};
(async () => {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const results = [];
  for (const c of input.calls) {
    try {
      const args = c.args || [];
      const value = c.module === 'popup' && c.fn === 'buildPayload'
        ? modules.popup.buildPayload(args[0], modules.cadence, modules.extract)
        : await modules[c.module][c.fn](...args);
      results.push({ value });
    } catch (e) {
      results.push({ error: String(e && e.message ? e.message : e) });
    }
  }
  process.stdout.write(JSON.stringify({ results }));
})();
