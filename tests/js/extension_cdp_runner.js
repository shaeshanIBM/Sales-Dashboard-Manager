// Minimal CDP runner for an unpacked extension's real service worker.
// Uses fictional local pages only and never visits IBM Sales Cloud.
const [wsUrl, fixtureUrl, fingerprint, employeeJson] = process.argv.slice(2);

async function connect(url) {
  const ws = new WebSocket(url);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = () => reject(new Error("websocket error"));
  });
  let nextId = 0;
  const pending = new Map();
  ws.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (!message.id || !pending.has(message.id)) return;
    const entry = pending.get(message.id);
    pending.delete(message.id);
    message.error ? entry.reject(new Error(JSON.stringify(message.error))) : entry.resolve(message.result);
  };
  const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    const id = ++nextId;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  });
  return { ws, send };
}

async function getServiceWorker(browser, expectedId) {
  for (let attempt = 0; attempt < 60; attempt++) {
    const targets = await browser.send("Target.getTargets");
    const worker = targets.targetInfos.find((target) =>
      target.type === "service_worker" && (!expectedId || target.url.includes(expectedId))
    );
    if (worker) return worker;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error("extension_service_worker_not_found");
}

(async () => {
  const browser = await connect(wsUrl);
  await browser.send("Target.setDiscoverTargets", { discover: true });
  let employee = null;
  try { employee = JSON.parse(employeeJson || "{}"); } catch (_) {}

  if (fixtureUrl) {
    await browser.send("Target.createTarget", { url: fixtureUrl });
  }

  const targets = await browser.send("Target.getTargets");
  const worker = await getServiceWorker(browser, null);
  const extensionId = worker.url.match(/^chrome-extension:\/\/([^/]+)/)?.[1];
  if (!extensionId) throw new Error("extension_id_not_found");

  await browser.send("Target.createTarget", { url: `chrome-extension://${extensionId}/popup.html` });
  let popup = null;
  for (let attempt = 0; attempt < 40; attempt++) {
    const targets = await browser.send("Target.getTargets");
    popup = targets.targetInfos.find((target) => target.url === `chrome-extension://${extensionId}/popup.html`);
    if (popup) break;
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  if (!popup) throw new Error("extension_popup_target_not_found");
  const attached = await browser.send("Target.attachToTarget", { targetId: popup.targetId, flatten: true });
  const sessionId = attached.sessionId;
  await browser.send("Runtime.enable", {}, sessionId);
  await browser.send("Page.enable", {}, sessionId);
  await browser.send("Page.navigate", { url: `chrome-extension://${extensionId}/popup.html` }, sessionId);
  await new Promise((resolve) => setTimeout(resolve, 1000));

  const evaluate = async (expression) => {
    const result = await browser.send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    }, sessionId);
    if (result.exceptionDetails) {
      const detail = result.exceptionDetails.exception && result.exceptionDetails.exception.description;
      throw new Error(detail || result.exceptionDetails.text || "runtime_evaluation_failed");
    }
    return result.result && result.result.value;
  };

  const contextProbe = await evaluate(`JSON.stringify({location:location.href,chrome:typeof chrome,runtime:typeof chrome.runtime})`);
  let context = null;
  try { context = JSON.parse(contextProbe); } catch (_) {}
  if (!context || context.chrome === "undefined" || context.runtime === "undefined") {
    throw new Error(`chrome_runtime_unavailable:${JSON.stringify(context || {})}`);
  }
  const identity = await evaluate(`chrome.runtime.sendMessage({type:"verify"})`);
  const pairing = await evaluate(`chrome.runtime.sendMessage({type:"pair"})`);

  let fixtureResult = null;
  if (pairing && pairing.ok && fingerprint) {
    const config = employee || {};
    const data = {
      mode: "fixture",
      sourceMode: "synthetic",
      employeeFingerprint: fingerprint,
      collectionId: "33333333-3333-4333-8333-333333333333",
      observedFilters: {
        ibm_cons_market: "CAN BU",
        offering_market: "Cybersecurity",
        quarters: ["NQ", "NQ+1", "NQ+2", "NQ+3"],
      },
      scope: {
        confirmedByUser: true,
        approvedOrigin: "https://fictional-org.lightning.force.com",
      },
      fixtureData: {
        rows: [
          { opportunity_id: "006FICT00000001AAA", account_id: "001FICT00000001AAA", account_name: "Fictional Account Ltd", name: "Opportunity A", owner: "Alex Alpha", stage: "Proposal", original_amount: 1000000, original_currency: "CAD", cad_amount: 1000000, close_date: "2027-03-31", probability: 60, collection_periods: ["NQ"] },
          { opportunity_id: "006FICT00000002AAA", account_id: "001FICT00000001AAA", account_name: "Fictional Account Ltd", name: "Opportunity B", owner: "Blair Beta", stage: "Proposal", original_amount: 500000, original_currency: "CAD", cad_amount: 500000, close_date: "2027-06-30", probability: 60, collection_periods: ["NQ"] },
          { opportunity_id: "006FICT00000003AAA", account_id: "001FICT00000001AAA", account_name: "Fictional Account Ltd", name: "Opportunity C", owner: "Alex Alpha", stage: "Negotiation", original_amount: 250000, original_currency: "CAD", cad_amount: 250000, close_date: "2027-09-30", probability: 75, collection_periods: ["NQ"] },
          { opportunity_id: "006FICT00000004AAA", account_id: "001FICT00000001AAA", account_name: "Fictional Account Ltd", name: "Opportunity D", owner: "Alex Alpha", stage: "Proposal", original_amount: 3000000, original_currency: "CAD", cad_amount: 3000000, close_date: "2027-12-31", probability: 60, collection_periods: ["NQ"] },
        ],
        teamByOpportunityId: {
          "006FICT00000001AAA": { status: "complete_verified", complete: true, verification_status: "verified_matched", matches: [{ employee_id: "emp_a", name: "Alex Alpha", role: "Manager" }, { employee_id: "emp_b", name: "Blair Beta", role: "Direct Report" }], diagnostics: { members_read: 2 }, reasons: [] },
          "006FICT00000002AAA": { status: "complete_verified", complete: true, verification_status: "verified_matched", matches: [{ employee_id: "emp_a", name: "Alex Alpha", role: "Manager" }], diagnostics: { members_read: 1 }, reasons: [] },
          "006FICT00000003AAA": { status: "complete_verified", complete: true, verification_status: "verified_matched", matches: [{ employee_id: "emp_b", name: "Blair Beta", role: "Direct Report" }], diagnostics: { members_read: 1 }, reasons: [] },
          "006FICT00000004AAA": { status: "complete_verified", complete: true, verification_status: "verified_no_match", matches: [], diagnostics: { members_read: 1 }, reasons: [] },
        },
        productsByOpportunityId: {
          "006FICT00000001AAA": [{ product_name: "Fictional Cyber Platform", original_amount: 1000000, original_currency: "CAD", cad_amount: 1000000 }],
          "006FICT00000003AAA": [{ product_name: "Fictional Security Expansion", original_amount: 250000, original_currency: "CAD", cad_amount: 250000 }],
        },
      },
    };
    fixtureResult = await evaluate(`chrome.runtime.sendMessage(${JSON.stringify({ type: "fixtureStart", ...data })})`);
  }

  process.stdout.write(JSON.stringify({
    extensionId,
    identityStatus: identity && (identity.status || null),
    pairingStatus: pairing && pairing.ok ? "approved" : (pairing && pairing.status) || null,
    fixtureStatus: fixtureResult && fixtureResult.status,
    fixtureAccepted: fixtureResult && fixtureResult.ok === true,
  }));
  browser.ws.close();
})().catch((error) => {
  process.stderr.write(String(error && error.stack ? error.stack : error));
  process.exit(1);
});
