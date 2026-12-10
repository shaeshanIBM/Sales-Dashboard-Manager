// Generic dispatcher so pytest can unit-test the pure functions of the extension scripts under node.
// stdin : { "calls": [ { "module": "scope" | "extract", "fn": "name", "args": [...] } ] }
// stdout: { "results": [ { "value": ... } | { "error": "message" } ] }   (promises are awaited)
const fs = require('fs');
const path = require('path');
const ext = path.resolve(__dirname, '../../extension');
const modules = {
  scope: require(path.join(ext, 'collection_scope.js')),
  extract: require(path.join(ext, 'opportunity_extract.js')),
};
(async () => {
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const results = [];
  for (const c of input.calls) {
    try {
      results.push({ value: await modules[c.module][c.fn](...(c.args || [])) });
    } catch (e) {
      results.push({ error: String(e && e.message ? e.message : e) });
    }
  }
  process.stdout.write(JSON.stringify({ results }));
})();
