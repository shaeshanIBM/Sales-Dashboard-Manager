importScripts("collection_scope.js", "opportunity_extract.js", "opportunity_team_extract.js", "cadence_collect.js", "employee_match.js", "popup_state.js", "collector_execution.js");

const PROGRESS_KEY = "collectionProgress";
const CONFIG_KEY = "employeeConfig";
const PAIRING_KEY = "receiverPairing";
const PREFLIGHT_KEY = "configurationCheck";
const RECEIVER_URL = "http://127.0.0.1:8502";
let interruptedRun = false;
let activeCollection = null;
const fixtureController = SFCollectorExecution.createController({
  fetchImpl: (...args) => fetch(...args),
  onProgress: (patch) => saveProgress(patch),
});

async function saveProgress(patch) {
  const saved = await chrome.storage.local.get(PROGRESS_KEY);
  const progress = SFPopupState.updateProgress(saved[PROGRESS_KEY], patch);
  await chrome.storage.local.set({ [PROGRESS_KEY]: progress });
  return progress;
}

const PAIRING_MESSAGES = {
  receiver_unreachable: "The local dashboard receiver is not reachable. Start the dashboard and try again.",
  receiver_identity_unconfirmed: "The local receiver could not be confirmed. Pairing was not started.",
  pairing_rejected: "The pairing request expired, was revoked or was not recognised. Start pairing again.",
  pairing_not_approved: "Pairing was not approved before it expired. Start pairing again.",
  receiver_unavailable: "The local receiver is unavailable. Check the dashboard and try again.",
  pairing_failed: "Pairing failed. Check receiver connectivity and try again.",
};

// Only controlled codes leave this module; raw browser/runtime messages never reach the popup.
function pairingFailure(error) {
  const code = SFCollectorExecution.safeReason(error, "pairing_failed");
  return { ok: false, status: "pairing_failed", reason: code, message: PAIRING_MESSAGES[code] || PAIRING_MESSAGES.pairing_failed };
}

async function receiverFetch(path, options) {
  let response;
  try {
    response = await fetch(RECEIVER_URL + path, Object.assign({
      method: "GET",
      cache: "no-store",
    }, options || {}));
  } catch (_) {
    throw new Error("receiver_unreachable");
  }
  let value = null;
  try { value = await response.json(); } catch (_) {}
  if (!response.ok) throw new Error(value && value.status ? value.status : `receiver_http_${response.status}`);
  return value;
}

async function inspectActivePage() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !Number.isInteger(tab.id)) throw new Error("No active tab.");
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["cadence_collect.js"] });
  const [result] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => {
      const titleAndText = `${document.title || ""} ${document.body ? document.body.innerText : ""}`;
      const cadencePresent = /ibm consulting cadence|consulting cadence/i.test(titleAndText);
      const observed = globalThis.SFCadenceCollect.observeCadenceFilters(document);
      const verified = globalThis.SFCadenceCollect.verifyRequestedFilters(null, observed);
      return {
        page_ready: location.protocol === "https:" && cadencePresent,
        page_label: cadencePresent ? "IBM Consulting Cadence detected" : "Cadence page not verified",
        observed_filters: { ibm_cons_market: observed.ibm_cons_market || null, offering_market: observed.offering_market || null, quarters: observed.quarters || [] },
        filter_status: verified.status,
        filter_mismatches: verified.mismatches,
      };
    },
  });
  return result && result.result;
}

async function verifyConfiguration() {
  const stored = await chrome.storage.local.get([CONFIG_KEY, PAIRING_KEY]);
  const local = SFPopupState.validateEmployeeConfig(stored[CONFIG_KEY], SFEmployeeMatch);
  let page = { page_ready: false, page_label: "Active page could not be inspected", observed_filters: {}, filter_status: "unverified", filter_mismatches: ["page_unavailable"] };
  try { page = await inspectActivePage(); } catch (_) {}

  let receiverConnectivity = false;
  let receiverPairing = false;
  let employeeConfiguration = local.ok;
  let schemaCompatibility = false;
  let identity = null;
  try {
    identity = await receiverFetch("/identity");
    receiverConnectivity = true;
  } catch (_) {}

  const pairing = stored[PAIRING_KEY];
  if (receiverConnectivity && pairing && pairing.credential) {
    try {
      const remote = await receiverFetch("/config", { headers: { "X-Receiver-Token": pairing.credential } });
      receiverPairing = true;
      schemaCompatibility = identity && identity.schema_version === "3.0" && remote.schema_version === "1.0";
      employeeConfiguration = employeeConfiguration && remote.configuration_fingerprint === identity.employee_configuration_fingerprint;
      if (local.ok) {
        const localFingerprint = await SFPopupState.configurationFingerprint(stored[CONFIG_KEY]);
        employeeConfiguration = employeeConfiguration && (!localFingerprint || localFingerprint === remote.configuration_fingerprint);
      }
    } catch (_) {}
  }

  const cadenceScope = page.filter_status === "verified";
  const selectorValidation = SFPopupState.evaluateReadiness({ approved_selector_configuration: false });
  const readiness = SFPopupState.evaluateReadiness({
    receiver_connectivity: receiverConnectivity,
    receiver_pairing: receiverPairing,
    employee_configuration: employeeConfiguration,
    schema_compatibility: schemaCompatibility,
    cadence_scope: cadenceScope,
    approved_selector_configuration: false,
  });
  const check = SFPopupState.evaluateConfiguration(local.count || 0, page.page_ready, page.filter_status);
  const state = {
    status: readiness.production_readiness ? "verified" : (local.ok ? "incomplete" : "missing"),
    employee_count: local.ok ? local.count : 0,
    page_ready: !!page.page_ready,
    page_label: page.page_label,
    observed_filters: page.observed_filters || {},
    filter_status: page.filter_status || "unverified",
    filter_mismatches: page.filter_mismatches || [],
    readiness,
    receiver_identity: identity && identity.receiver_id,
    remediations: {
      receiver_connectivity: receiverConnectivity ? null : "Start the dashboard with Streamlit; keep it bound to 127.0.0.1:8502.",
      receiver_pairing: receiverPairing ? null : "Pair the extension: approve the pending request in the dashboard sidebar.",
      employee_configuration: employeeConfiguration ? null : "Import the dashboard employee configuration JSON.",
      schema_compatibility: schemaCompatibility ? null : "Receiver and extension employee configuration schema/fingerprint do not match.",
      cadence_scope: cadenceScope ? null : "Open Cadence and verify CAN BU, Cybersecurity, and NQ through NQ+3.",
      approved_selector_configuration: "Approved live selectors are not configured; production collection stays disabled.",
      production_readiness: readiness.production_readiness ? null : "Resolve all readiness checks before production collection can be enabled.",
    },
    message: readiness.production_readiness ? "All currently available checks pass; approved selector activation is still required." : "Production collection remains gated. Resolve each failed readiness check.",
  };
  await chrome.storage.local.set({ [PREFLIGHT_KEY]: state });
  return state;
}

async function startPairing() {
  const identity = await receiverFetch("/identity");
  if (!identity || identity.receiver_id !== "sales-dashboard-loopback-v1") throw new Error("receiver_identity_unconfirmed");
  const pairing = await receiverFetch("/pair/start", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  await chrome.storage.local.set({ [PAIRING_KEY]: { pairing_id: pairing.pairing_id, pairing_nonce: pairing.pairing_nonce, credential: null } });
  for (let attempt = 0; attempt < 60; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 1000));
    try {
      const result = await receiverFetch("/pair/status", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pairing_id: pairing.pairing_id, pairing_nonce: pairing.pairing_nonce }) });
      if (result.status === "approved" && result.credential) {
        await chrome.storage.local.set({ [PAIRING_KEY]: { pairing_id: pairing.pairing_id, pairing_nonce: null, credential: result.credential } });
        return { ok: true, pairing_id: pairing.pairing_id };
      }
    } catch (error) {
      // A definitive receiver answer (expired, revoked or unrecognised) ends the attempt; transient errors keep waiting.
      if (error && error.message === "invalid_pairing_request") throw new Error("pairing_rejected");
    }
  }
  throw new Error("pairing_not_approved");
}

function trustedSender(sender) {
  return sender && sender.id === chrome.runtime.id && typeof sender.url === "string" && sender.url.startsWith(`chrome-extension://${chrome.runtime.id}/`);
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!trustedSender(sender) || !message || typeof message.type !== "string") {
    sendResponse({ ok: false, status: "untrusted_message" });
    return false;
  }
  if (message.type === "pair") {
    startPairing().then((result) => sendResponse(result)).catch((error) => sendResponse(pairingFailure(error)));
    return true;
  }
  if (message.type === "verify") {
    verifyConfiguration().then(sendResponse).catch(() => sendResponse({ status: "error", message: "Configuration check failed." }));
    return true;
  }
  if (message.type === "start") {
    verifyConfiguration().then(async (configuration) => {
      const gate = SFCollectorExecution.gateProduction({ configuration });
      if (!configuration.readiness || !configuration.readiness.production_readiness) {
        await saveProgress({ status: "blocked", stage: "Collection gate", completeness: "incomplete", message: "Collection blocked by failed readiness checks. Nothing was collected or sent." });
        sendResponse({ ok: false, status: "blocked", reason: gate.reason });
        return;
      }
      await saveProgress({ status: "blocked", stage: "Production activation", completeness: "incomplete", message: "Production readiness passes but live collection is disabled pending approved live selector approval. Nothing was collected or sent." });
      sendResponse({ ok: false, status: "blocked", reason: gate.reason });
    }).catch(async () => {
      await saveProgress({ status: "failed", stage: "Configuration check", completeness: "incomplete", message: "Configuration check failed. Nothing was collected or sent." });
      sendResponse({ ok: false, status: "failed" });
    });
    return true;
  }
  if (message.type === "fixtureStart") {
    if (message.mode !== "fixture" || message.sourceMode !== "synthetic" || interruptedRun) {
      sendResponse({ ok: false, status: "blocked", reason: "synthetic_fixture_mode_required" });
      return false;
    }
    chrome.storage.local.get([PAIRING_KEY, CONFIG_KEY]).then(async (stored) => {
      const pairing = stored[PAIRING_KEY];
      const local = SFPopupState.validateEmployeeConfig(stored[CONFIG_KEY], SFEmployeeMatch);
      if (activeCollection && fixtureController.isActive()) {
        sendResponse({ ok: false, status: "blocked", reason: "active_collection_exists" });
        return;
      }
      activeCollection = fixtureController;
      try {
        const result = await fixtureController.runFixture({
          mode: "fixture",
          sourceMode: "synthetic",
          employeeFingerprint: message.employeeFingerprint,
          pairingCredential: pairing && pairing.credential,
          collectionId: message.collectionId,
          observedFilters: message.observedFilters,
          scope: message.scope,
          fixtureData: message.fixtureData,
        });
        if (result.ok) await saveProgress({ status: "completed", stage: "Receiver accepted", completeness: "complete", message: "Synthetic fixture collection accepted by the local receiver." });
        else await saveProgress({ status: result.status === "stopped" ? "stopped" : "failed", stage: "Fixture collection", completeness: "incomplete", message: `Synthetic fixture collection did not complete: ${result.reason || result.status}. No valid production snapshot was changed.` });
        sendResponse(result);
      } finally {
        activeCollection = null;
      }
    }).catch((error) => sendResponse({ ok: false, status: "failed", reason: SFCollectorExecution.safeReason(error) }));
    return true;
  }
  if (message.type === "stop") {
    if (fixtureController.isActive()) fixtureController.cancel();
    saveProgress({ status: "stopped", stage: "Stopped", completeness: "incomplete", message: "Collection stopped. This run is not complete." }).then(() => sendResponse({ ok: true }));
    return true;
  }
  sendResponse({ ok: false, status: "unsupported_message_type" });
  return false;
});

chrome.runtime.onSuspend.addListener(() => {
  interruptedRun = true;
  if (activeCollection && activeCollection.isActive()) activeCollection.cancel();
  saveProgress({ status: "interrupted", stage: "Interrupted", completeness: "incomplete", message: "The service worker stopped during collection. No automatic resume was performed." });
});
