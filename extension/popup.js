const byId = (id) => document.getElementById(id);
const CONFIG_KEY = "employeeConfig";
const PROGRESS_KEY = "collectionProgress";
const PREFLIGHT_KEY = "configurationCheck";

function showConfiguration(state) {
  if (!state) return;
  const readiness = state.readiness || {};
  const remediations = state.remediations || {};
  const setReady = (id, value) => { byId(id).textContent = value ? "Ready" : "Failed"; };
  setReady("readyConnectivity", readiness.receiver_connectivity);
  setReady("readyPairing", readiness.receiver_pairing);
  setReady("readyEmployees", readiness.employee_configuration);
  setReady("readySchema", readiness.schema_compatibility);
  setReady("readyCadence", readiness.cadence_scope);
  setReady("readySelectors", readiness.approved_selector_configuration);
  byId("readyProduction").textContent = readiness.production_readiness ? "Ready" : "GATED";
  const failed = Object.entries(remediations).filter((entry) => entry[1]).map((entry) => entry[1]);
  byId("readinessRemediation").textContent = failed.length ? failed.join(" ") : "Production readiness is complete.";
  byId("readinessRemediation").className = `state ${readiness.production_readiness ? "good" : "warn"}`;
  byId("readiness").textContent = state.page_label || (state.page_ready ? "IBM Consulting Cadence detected" : "Cadence page not verified");
  const observed = state.observed_filters || {};
  byId("observedCons").textContent = `Observed: ${observed.ibm_cons_market || "not verified"}`;
  byId("observedOffering").textContent = `Observed: ${observed.offering_market || "not verified"}`;
  byId("observedQuarters").textContent = `Observed: ${(observed.quarters || []).join(", ") || "not verified"}`;
  byId("employeeCount").textContent = `${state.employee_count || 0} configured`;
  byId("configStatus").textContent = state.employee_count ? (state.status === "verified" ? "Verified" : "Loaded; verification pending") : "Not configured";
  const panel = byId("configurationStatus");
  panel.textContent = state.message || "Configuration has not been verified.";
  panel.className = `state ${state.status === "verified" ? "good" : state.status === "error" ? "error" : "warn"}`;
}

function showProgress(progress) {
  const state = SFPopupState.updateProgress(progress, {});
  byId("periodProgress").textContent = `${state.completed_quarters.length} of ${state.required_quarters.length} complete`;
  byId("discovered").textContent = state.discovered_opportunities;
  byId("unique").textContent = state.unique_opportunities;
  byId("teamsChecked").textContent = state.opportunity_teams_checked;
  byId("matching").textContent = state.matching_opportunities;
  byId("unrelated").textContent = state.verified_unrelated_opportunities;
  byId("unverified").textContent = state.unverified_opportunities;
  byId("productsChecked").textContent = state.product_pages_checked;
  byId("productLines").textContent = state.product_lines_extracted;
  byId("failures").textContent = state.extraction_failures;
  byId("completeness").textContent = state.completeness.replaceAll("_", " ");
  byId("stage").textContent = state.stage;
  byId("progressMessage").textContent = state.message;
  byId("progressMessage").className = `state ${["failed", "stopped", "interrupted", "blocked"].includes(state.status) ? "warn" : state.status === "completed" ? "good" : ""}`;
}

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !Number.isInteger(tab.id)) throw new Error("No active tab.");
  return tab;
}

byId("verify").addEventListener("click", async () => {
  byId("configMessage").textContent = "Checking the active page and local configuration...";
  try {
    const tab = await activeTab();
    const state = await chrome.runtime.sendMessage({ type: "verify", tabId: tab.id });
    showConfiguration(state);
    byId("configMessage").textContent = "";
  } catch (_) {
    byId("configMessage").textContent = "Could not verify this tab. Open the Cadence page and try again.";
  }
});

byId("employeeFile").addEventListener("change", async (event) => {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  try {
    const parsed = JSON.parse(await file.text());
    const result = SFPopupState.validateEmployeeConfig(parsed);
    if (!result.ok) throw new Error(result.error);
    await chrome.storage.local.set({ [CONFIG_KEY]: parsed });
    byId("configMessage").textContent = `Local employee configuration loaded: ${result.count} employees.`;
    const checked = await chrome.storage.local.get(PREFLIGHT_KEY);
    if (!checked[PREFLIGHT_KEY]) showConfiguration({ status: "incomplete", employee_count: result.count, message: "Employee configuration loaded. Verify the Cadence page and filters." });
  } catch (error) {
    byId("configMessage").textContent = `Configuration not loaded: ${error.message}`;
  } finally {
    event.target.value = "";
  }
});

byId("start").addEventListener("click", async () => {
  try {
    const tab = await activeTab();
    const response = await chrome.runtime.sendMessage({ type: "start", tabId: tab.id });
    if (!response || response.ok !== false) {
      showProgress(SFPopupState.updateProgress(null, { status: "failed", stage: "Start", completeness: "incomplete", message: "Collection start did not receive an expected blocked response." }));
    }
  } catch (_) {
    showProgress(SFPopupState.updateProgress(null, { status: "failed", stage: "Start", completeness: "incomplete", message: "Start failed. Nothing was collected or sent." }));
  }
});

byId("stop").addEventListener("click", () => chrome.runtime.sendMessage({ type: "stop" }));

byId("pair").addEventListener("click", async () => {
  byId("readinessRemediation").textContent = "Pairing in progress. Approve the request in the dashboard, then wait for credential pickup.";
  try {
    const result = await chrome.runtime.sendMessage({ type: "pair" });
    byId("readinessRemediation").textContent = result.ok ? "Pairing complete. Credential received in the trusted extension context." : `Pairing failed: ${result.message || result.status}`;
  } catch (_) {
    byId("readinessRemediation").textContent = "Pairing failed. Check receiver connectivity and try again.";
  }
});

chrome.storage.local.get([CONFIG_KEY, PROGRESS_KEY, PREFLIGHT_KEY]).then((stored) => {
  const config = SFPopupState.validateEmployeeConfig(stored[CONFIG_KEY]);
  if (stored[PREFLIGHT_KEY]) showConfiguration(stored[PREFLIGHT_KEY]);
  else showConfiguration({ status: config.ok ? "incomplete" : "missing", employee_count: config.ok ? config.count : 0, message: config.ok ? "Employee configuration loaded. Verify the Cadence page and filters." : "Import the local employee configuration." });
  showProgress(stored[PROGRESS_KEY] || SFPopupState.emptyProgress());
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local") return;
  if (changes[PROGRESS_KEY]) showProgress(changes[PROGRESS_KEY].newValue);
  if (changes[PREFLIGHT_KEY]) showConfiguration(changes[PREFLIGHT_KEY].newValue);
});