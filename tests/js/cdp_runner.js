// Loads a local HTML file in headless Chrome in REAL time (scroll events and timers behave as in a normal browser;
// --virtual-time-budget does not deliver repeated scroll events) and prints the page's `data-sf-result` body attribute.
// usage: node cdp_runner.js <chrome-executable> <file.html> <user-data-dir> [timeout-ms]
const { spawn } = require('child_process');

const [chromePath, file, profile, timeoutArg] = process.argv.slice(2);
const timeoutMs = Number(timeoutArg || 60000);

const chrome = spawn(
  chromePath,
  ['--headless=new', '--disable-gpu', '--no-sandbox', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'],
  { stdio: ['ignore', 'ignore', 'pipe'] }
);

let finished = false;
const done = (code, out, err) => {
  if (finished) return;
  finished = true;
  if (err) process.stderr.write(err + '\n');
  chrome.kill('SIGKILL');
  // exit only after stdout has been flushed (large results are otherwise truncated)
  process.stdout.write(out || '', () => process.exit(code));
};
setTimeout(() => done(2, '', 'timed out waiting for the extraction result'), timeoutMs);

let buf = '';
chrome.stderr.on('data', (d) => {
  buf += d.toString();
  const m = buf.match(/DevTools listening on (ws:\/\/\S+)/);
  if (m) {
    buf = '';
    run(m[1]).catch((e) => done(1, '', String(e && e.stack ? e.stack : e)));
  }
});

async function run(wsUrl) {
  const ws = new WebSocket(wsUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej(new Error('websocket error')); });
  let id = 0;
  const pending = new Map();
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && pending.has(msg.id)) {
      const { res, rej } = pending.get(msg.id);
      pending.delete(msg.id);
      msg.error ? rej(new Error(msg.error.message)) : res(msg.result);
    }
  };
  const send = (method, params = {}, sessionId) =>
    new Promise((res, rej) => {
      const i = ++id;
      pending.set(i, { res, rej });
      ws.send(JSON.stringify({ id: i, method, params, sessionId }));
    });

  const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
  await send('Page.enable', {}, sessionId);
  await send('Page.navigate', { url: 'file://' + file }, sessionId);
  for (;;) {
    await new Promise((r) => setTimeout(r, 100));
    const r = await send('Runtime.evaluate', { expression: "document.body && document.body.getAttribute('data-sf-result') || ''", returnByValue: true }, sessionId);
    if (r.result && r.result.value) return done(0, r.result.value, '');
  }
}
