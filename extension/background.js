importScripts("cadence_collect.js", "employee_match.js", "popup_state.js");

const PROGRESS_KEY = "collectionProgress";
const CONFIG_KEY = "employeeConfig";
const PREFLIGHT_KEY = "configurationCheck";

async function saveProgress(patch) {
  const saved = await chrome.storage.local.get(PROGRESS_KEY);
  const progress = SFPopupState.updateProgress(saved[PROGRESS_KEY], patch);
  await chrome.storage.local.set({ [PROGRESS_KEY]: progress });
  return progress;
}

async function inspectActivePage(tabId) {
  await chrome.scripting.executeScript({ target: { tabId }, files: ["cadence_collect.js"] });
  const [result] = await chrome.scripting.executeScript({
    target: { tabId },
    func: () => {
      const titleAndText = `${document.title || ""} ${document.body ? document.body.innerText : ""}`;
      const cadencePresent = /ibm consulting cadence|consulting cadence/i.test(titleAndText);
      const observed = globalThis.SFCadenceCollect.observeCadenceFilters(document);
      const verified = globalThis.SFCadenceCollect.verifyRequestedFilters(null, observed);
      return {
        page_ready: location.protocol === "https:" && cadencePresent,
        page_label: cadencePresent ? "IBM Consulting Cadence detected" : "Cadence page not verified",
        observed_filters: {
          ibm_cons_market: observed.ibm_cons_market || null,
          offering_market: observed.offering_market || null,
          quarters: observed.quarters || [],
        },
        filter_status: verified.status,
        filter_mismatches: verified.mismatches,
      };
    },
  });
  return result && result.result;
}

async function verifyConfiguration(tabId) {
  const stored = await chrome.storage.local.get([CONFIG_KEY]);
  const configured = SFPopupState.validateEmployeeConfig(stored[CONFIG_KEY], SFEmployeeMatch);
  if (!configured.ok) {
    const state = { status: "missing", employee_count: 0, page_ready: false, filter_status: "unverified", message: "Import the local employee configuration." };
    await chrome.storage.local.set({ [PREFLIGHT_KEY]: state });
    return state;
  }
  let page;
  try {
    page = await inspectActivePage(tabId);
  } catch (_) {
    page = { page_ready: false, page_label: "Active page could not be inspected", observed_filters: {}, filter_status: "unverified", filter_mismatches: ["page_unavailable"] };
  }
  const check = SFPopupState.evaluateConfiguration(configured.count, page.page_ready, page.filter_status);
  const verified = check.verified;
  const state = {
    status: check.status,
    employee_count: configured.count,
    page_ready: !!page.page_ready,
    page_label: page.page_label,
    observed_filters: page.observed_filters || {},
    filter_status: page.filter_status || "unverified",
    filter_mismatches: page.filter_mismatches || [],
    message: verified ? "Filters observed as requested; collection remains gated." : "Configuration needs a verified Cadence page and all required filters.",
  };
  await chrome.storage.local.set({ [PREFLIGHT_KEY]: state });
  return state;
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.type === "verify") {
    verifyConfiguration(message.tabId).then(sendResponse).catch(() => sendResponse({ status: "error", message: "Configuration check failed." }));
    return true;
  }
  if (message.type === "start") {
    verifyConfiguration(message.tabId).then(async (configuration) => {
      await saveProgress({
        status: "blocked",
        stage: "Collection gate",
        completeness: "incomplete",
        message: configuration.status === "verified"
          ? "Collection is disabled pending approved selector validation and Milestone 6 receiver hardening. Nothing was collected or sent."
          : "Collection did not start because configuration is not verified.",
      });
      sendResponse({ ok: false, status: "blocked" });
    }).catch(async () => {
      await saveProgress({ status: "failed", stage: "Configuration check", completeness: "incomplete", message: "Configuration check failed. Nothing was collected or sent." });
      sendResponse({ ok: false, status: "failed" });
    });
    return true;
  }
  if (message.type === "stop") {
    saveProgress({ status: "stopped", stage: "Stopped", completeness: "incomplete", message: "Collection stopped. This run is not complete." })
      .then(() => sendResponse({ ok: true }));
    return true;
  }
  return false;
});
