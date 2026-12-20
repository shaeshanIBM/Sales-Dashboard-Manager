(function (root, factory) {
  const Match = typeof module !== "undefined" && module.exports ? require("./employee_match.js") : root.SFEmployeeMatch;
  const api = factory(Match);
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SFPopupState = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (Match) {
  const REQUIRED_QUARTERS = ["NQ", "NQ+1", "NQ+2", "NQ+3"];
  const TERMINAL_STATES = new Set(["completed", "partial", "stopped", "interrupted", "failed", "blocked"]);

  function validateEmployeeConfig(data) {
    if (!data || typeof data !== "object" || !data.manager || !Array.isArray(data.direct_reports)) {
      return { ok: false, error: "Expected manager and direct_reports in the employee configuration." };
    }
    const records = [data.manager, ...data.direct_reports];
    const employees = records.map((record, index) => ({
      employee_id: record.employee_id,
      display_name: record.display_name,
      role: index === 0 ? "manager" : "direct_report",
      aliases: record.aliases || [],
      salesforce_user_id: record.salesforce_user_id || null,
    }));
    if (employees.some((employee) => !Array.isArray(employee.aliases))) {
      return { ok: false, error: "Employee aliases must be lists." };
    }
    try {
      Match.createMatcher(employees);
    } catch (error) {
      return { ok: false, error: error.message };
    }
    return { ok: true, employees, count: employees.length };
  }

  async function configurationFingerprint(data) {
    if (!data || typeof data !== "object" || !data.manager || !Array.isArray(data.direct_reports)) return null;
    const records = [data.manager, ...data.direct_reports];
    const employees = records.map((record, index) => ({
      employee_id: record.employee_id,
      display_name: record.display_name,
      role: index === 0 ? "manager" : "direct_report",
      aliases: record.aliases || [],
      salesforce_user_id: record.salesforce_user_id || null,
    }));
    const package = { schema: "1.0", employees };
    const canonicalize = (value) => {
      if (Array.isArray(value)) return value.map(canonicalize);
      if (value && typeof value === "object") {
        return Object.keys(value).sort().reduce((out, key) => { out[key] = canonicalize(value[key]); return out; }, {});
      }
      return value;
    };
    const bytes = new TextEncoder().encode(JSON.stringify(canonicalize(package)));
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(digest)).map((byte) => byte.toString(16).padStart(2, "0")).join("");
  }

  function evaluateReadiness(checks) {
    const input = checks || {};
    const result = {
      receiver_connectivity: input.receiver_connectivity === true,
      receiver_pairing: input.receiver_pairing === true,
      employee_configuration: input.employee_configuration === true,
      schema_compatibility: input.schema_compatibility === true,
      cadence_scope: input.cadence_scope === true,
      approved_selector_configuration: input.approved_selector_configuration === true,
      production_readiness: false,
    };
    result.production_readiness = result.receiver_connectivity && result.receiver_pairing &&
      result.employee_configuration && result.schema_compatibility && result.cadence_scope &&
      result.approved_selector_configuration;
    return result;
  }

  function evaluateConfiguration(employeeCount, pageReady, filterStatus) {
    if (!employeeCount) return { status: "missing", verified: false };
    const verified = pageReady === true && filterStatus === "verified";
    return { status: verified ? "verified" : "incomplete", verified };
  }

  function emptyProgress() {
    return {
      status: "idle",
      stage: "Ready",
      required_quarters: REQUIRED_QUARTERS.slice(),
      completed_quarters: [],
      discovered_opportunities: 0,
      unique_opportunities: 0,
      opportunity_teams_checked: 0,
      matching_opportunities: 0,
      verified_unrelated_opportunities: 0,
      unverified_opportunities: 0,
      product_pages_checked: 0,
      product_lines_extracted: 0,
      extraction_failures: 0,
      completeness: "not_started",
      message: "No collection started.",
      updated_at: new Date().toISOString(),
    };
  }

  function updateProgress(previous, patch) {
    const next = Object.assign(emptyProgress(), previous || {}, patch || {});
    next.required_quarters = REQUIRED_QUARTERS.slice();
    next.completed_quarters = REQUIRED_QUARTERS.filter((quarter) => (patch && patch.completed_quarters || next.completed_quarters || []).includes(quarter));
    for (const key of [
      "discovered_opportunities", "unique_opportunities", "opportunity_teams_checked",
      "matching_opportunities", "verified_unrelated_opportunities", "unverified_opportunities",
      "product_pages_checked", "product_lines_extracted", "extraction_failures",
    ]) {
      next[key] = Number.isFinite(Number(next[key])) ? Math.max(0, Math.floor(Number(next[key]))) : 0;
    }
    if (TERMINAL_STATES.has(next.status) && next.status !== "completed") next.completeness = "incomplete";
    if (next.status === "completed" && next.completed_quarters.length !== REQUIRED_QUARTERS.length) {
      next.status = "partial";
      next.completeness = "incomplete";
      next.message = "Collection did not verify all required quarter periods.";
    }
    next.updated_at = new Date().toISOString();
    return next;
  }

  function buildPayload(input, cadenceApi, opportunityApi) {
    const source = input || {};
    const run = source.result || {};
    const cryptoApi = globalThis.crypto;
    const collectionId = source.collection_id || (cryptoApi && cryptoApi.randomUUID ? cryptoApi.randomUUID() : null);
    if (!collectionId) throw new Error("A secure collection identifier could not be generated.");
    const observed = source.observed_filters || {};
    const verification = cadenceApi.verifyRequestedFilters({
      ibm_cons_market: "CAN BU",
      offering_market: "Cybersecurity",
      relative_quarters: REQUIRED_QUARTERS,
    }, observed);
    const rows = Array.isArray(run.rows) ? run.rows : [];
    const memberships = (Array.isArray(run.memberships) ? run.memberships : []).filter((record) =>
      record && record.source === "opportunity_team" && rows.some((row) => row.opportunity_id === record.opportunity_id)
    );
    const membershipIds = new Set(memberships.map((record) => record.opportunity_id));
    const membershipCoverageComplete = membershipIds.size === rows.length && memberships.every((record) =>
      ["verified_matched", "verified_no_match", "verified_empty"].includes(record.verification_status)
    );
    const products = Array.isArray(run.products) ? run.products.filter((product) => product && product.opportunity_id) : [];
    const completed = new Set();
    (run.diagnostics && run.diagnostics.period_results || []).forEach((period) => {
      if (period.status === "complete") {
        const label = String(period.period || "");
        if (REQUIRED_QUARTERS.includes(label)) completed.add(label);
        (period.relative_quarters || []).forEach((quarter) => {
          if (REQUIRED_QUARTERS.includes(quarter)) completed.add(quarter);
        });
      }
    });
    if (run.complete && verification.status === "verified") REQUIRED_QUARTERS.forEach((quarter) => completed.add(quarter));

    const productFailures = products.filter((product) => product.extraction_status === "failed").length;
    const isComplete = run.status === "complete" && run.complete === true && verification.status === "verified" &&
      membershipCoverageComplete &&
      completed.size === REQUIRED_QUARTERS.length && productFailures === 0;
    const extraction = {
      rows,
      complete: isComplete,
      scope: { listName: "IBM Consulting Cadence" },
      status: isComplete ? "complete" : (run.status || "partial"),
      reasons: isComplete ? [] : ["collection_not_fully_verified"],
      diagnostics: {
        duplicates: Number((run.diagnostics && run.diagnostics.duplicates_dropped) || 0),
        conflicts: Array.isArray(run.diagnostics && run.diagnostics.conflicts) ? run.diagnostics.conflicts.length : 0,
      },
    };
    const payload = opportunityApi.toPayload(extraction, memberships);
    payload.products = products;
    payload.metadata.collection_id = collectionId;
    payload.metadata.source_mode = source.source_mode === "synthetic" ? "synthetic" : "production";
    if (payload.metadata.source_mode === "synthetic") {
      payload.opportunities.forEach((opportunity) => { opportunity.is_sample_data = true; });
    }
    payload.metadata.collected_at = new Date().toISOString();
    payload.metadata.employee_configuration_fingerprint = source.employee_configuration_fingerprint || null;
    payload.metadata.completion_status = isComplete ? "completed" :
      (run.status === "cancelled" || run.reason === "cancelled" ? "stopped" : "partial");
    payload.metadata.cadence_scope = {
      source: "ibm_consulting_cadence",
      requested: {
        ibm_cons_market: "CAN BU",
        offering_market: "Cybersecurity",
        relative_quarters: REQUIRED_QUARTERS.slice(),
      },
      observed_filters: {
        ibm_cons_market: observed.ibm_cons_market || null,
        offering_market: observed.offering_market || null,
        quarters: Array.isArray(observed.quarters) ? observed.quarters : [],
      },
      periods: Array.isArray(source.periods) ? source.periods : [],
      collected_at: payload.metadata.collected_at,
      completeness_status: isComplete ? "complete" : "partial",
    };
    payload.metadata.diagnostics = {
      ...(payload.metadata.diagnostics || {}),
      required_periods: REQUIRED_QUARTERS.length,
      completed_periods: completed.size,
      discovered_opportunities: Number(source.discovered_opportunities || rows.length),
      unique_opportunities: rows.length,
      opportunity_teams_checked: memberships.length,
      matching_opportunities: memberships.filter((record) => record.verification_status === "verified_matched").length,
      verified_unrelated_opportunities: memberships.filter((record) => record.verification_status === "verified_no_match" || record.verification_status === "verified_empty").length,
      unverified_opportunities: memberships.filter((record) => !["verified_matched", "verified_no_match", "verified_empty"].includes(record.verification_status)).length,
      product_pages_checked: Number(source.product_pages_checked || 0),
      product_lines_extracted: products.filter((product) => product.extraction_status !== "failed").length,
      extraction_failures: productFailures,
      filter_verification: verification.status,
      completeness_status: isComplete ? "complete" : "partial",
    };
    return payload;
  }

  function validatePayload(payload) {
    if (!payload || payload.schema_version !== "3.0") return { ok: false, reason: "schema_version_must_be_3.0" };
    if (!Array.isArray(payload.opportunities) || !Array.isArray(payload.products) || !Array.isArray(payload.opportunity_memberships)) {
      return { ok: false, reason: "payload_arrays_missing" };
    }
    if (Object.prototype.hasOwnProperty.call(payload, "account_memberships")) return { ok: false, reason: "legacy_account_memberships_not_accepted" };
    if (payload.opportunity_memberships.some((record) => record.source !== "opportunity_team")) {
      return { ok: false, reason: "membership_source_must_be_opportunity_team" };
    }
    if (payload.metadata && payload.metadata.completion_status === "completed" &&
        (!payload.metadata.cadence_scope || payload.metadata.cadence_scope.completeness_status !== "complete")) {
      return { ok: false, reason: "partial_collection_cannot_be_completed" };
    }
    if (payload.metadata && payload.metadata.completion_status === "completed") {
      const membershipIds = new Set(payload.opportunity_memberships.map((record) => record.opportunity_id));
      const verified = payload.opportunity_memberships.every((record) =>
        ["verified_matched", "verified_no_match", "verified_empty"].includes(record.verification_status)
      );
      if (membershipIds.size !== payload.opportunities.length || !verified) {
        return { ok: false, reason: "completed_payload_requires_verified_membership_for_each_opportunity" };
      }
    }
    return { ok: true };
  }

  return { REQUIRED_QUARTERS, validateEmployeeConfig, configurationFingerprint, evaluateReadiness, evaluateConfiguration, emptyProgress, updateProgress, buildPayload, validatePayload };
});