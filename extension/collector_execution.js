// M6.3 execution layer for the existing M5.3R orchestration modules.
// Production navigation and collection remain disabled. Synthetic fixture execution is isolated.
(function (root, factory) {
  const api = factory(
    typeof module !== "undefined" && module.exports ? require("./cadence_collect.js") : root.SFCadenceCollect,
    typeof module !== "undefined" && module.exports ? require("./opportunity_extract.js") : root.SFOppExtract,
    typeof module !== "undefined" && module.exports ? require("./opportunity_team_extract.js") : root.SFOppTeamExtract,
    typeof module !== "undefined" && module.exports ? require("./popup_state.js") : root.SFPopupState
  );
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SFCollectorExecution = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (Cadence, Opportunity, Team, Popup) {
  const FICTIONAL_ORIGIN = "https://fictional-org.lightning.force.com";
  const RECEIVER_URL = "http://127.0.0.1:8502";

  function gateProduction() {
    return {
      ok: false,
      status: "blocked",
      reason: "production_collection_disabled_pending_approved_live_selectors",
    };
  }

  function gateFixture(input) {
    const scope = input && input.scope;
    if (!scope || scope.confirmedByUser !== true) return { ok: false, reason: "explicit_fixture_scope_confirmation_required" };
    if (scope.approvedOrigin !== FICTIONAL_ORIGIN) return { ok: false, reason: "fixture_origin_must_be_approved_fictional_origin" };
    if (input.mode !== "fixture" || input.sourceMode !== "synthetic") return { ok: false, reason: "fixture_mode_required" };
    if (!input.employeeFingerprint || !input.pairingCredential) return { ok: false, reason: "fixture_requires_pairing_and_employee_configuration" };
    if (!input.observedFilters || input.observedFilters.ibm_cons_market !== "CAN BU" ||
        input.observedFilters.offering_market !== "Cybersecurity") return { ok: false, reason: "fixture_filters_not_verified" };
    const quarters = input.observedFilters.quarters || [];
    if (JSON.stringify(quarters) !== JSON.stringify(Cadence.REQUESTED_QUARTERS)) return { ok: false, reason: "fixture_quarters_not_verified" };
    return { ok: true };
  }

  async function submitPayload(payload, credential, fetchImpl, options) {
    const fetcher = fetchImpl || (typeof fetch === "function" ? fetch : null);
    if (!fetcher) throw new Error("receiver_fetch_unavailable");
    if (!payload || payload.schema_version !== "3.0") throw new Error("invalid_schema_payload");
    if (!credential) throw new Error("pairing_credential_required");
    const retries = Math.max(0, Math.min(2, Number((options && options.retries) || 0)));
    let lastError = null;
    for (let attempt = 0; attempt <= retries; attempt++) {
      try {
        const response = await fetcher(RECEIVER_URL + "/data", {
          method: "POST",
          cache: "no-store",
          headers: { "Content-Type": "application/json", "X-Receiver-Token": credential },
          body: JSON.stringify(payload),
        });
        let body = null;
        try { body = await response.json(); } catch (_) {}
        if (response.status === 201 || response.status === 200) {
          if (body && (body.status === "stored" || body.status === "duplicate")) {
            return { accepted: true, status: body.status, http_status: response.status };
          }
          throw new Error("receiver_response_not_accepted");
        }
        throw new Error(body && body.status ? `receiver_${body.status}` : `receiver_http_${response.status}`);
      } catch (error) {
        lastError = error;
        if (attempt < retries) await new Promise((resolve) => setTimeout(resolve, 250 * (attempt + 1)));
      }
    }
    throw lastError || new Error("receiver_submission_failed");
  }

  function createController(dependencies) {
    const deps = dependencies || {};
    let active = false;
    let cancelled = false;
    let interrupted = false;

    function cancel() {
      cancelled = true;
    }

    async function runFixture(input) {
      if (active) return { status: "blocked", ok: false, reason: "active_collection_exists" };
      const gate = gateFixture(input);
      if (!gate.ok) return { status: "blocked", ok: false, reason: gate.reason };
      active = true;
      cancelled = false;
      interrupted = false;
      const fixture = input.fixtureData || {};
      const rows = Array.isArray(fixture.rows) ? fixture.rows : [];
      const teamById = fixture.teamByOpportunityId || {};
      const productById = fixture.productsByOpportunityId || {};
      try {
        const periodPlan = Cadence.planQuarterCollection("simultaneous", Cadence.REQUESTED_QUARTERS);
        const result = await Cadence.orchestrate({
          scope: input.scope,
          periodPlan,
          retries: 1,
          retryDelayMs: 25,
          cancelRequested: () => cancelled,
          extractOpportunityTable: async () => ({ complete: true, rows: rows.map((row) => ({ ...row })), reasons: [] }),
          collectOpportunityTeam: async (row) => teamById[row.opportunity_id] || { status: "incomplete", diagnostics: { fixtures: true } },
          membershipRecord: (team, row) => {
            const normalized = { ...team, opportunity_id: row.opportunity_id, extracted_at: team.extracted_at || new Date().toISOString(), complete: team.status === "complete_verified" || team.status === "empty_verified" || team.complete === true };
            if (!normalized.verification_status) {
              if (team.status === "complete_verified") normalized.verification_status = (team.matches || []).length ? "verified_matched" : "verified_no_match";
              else if (team.status === "empty_verified") normalized.verification_status = "verified_empty";
              else normalized.verification_status = "unverified";
            }
            normalized.diagnostics = Object.assign({ members_read: (team.matches || []).length }, team.diagnostics || {});
            normalized.reasons = Array.isArray(team.reasons) ? team.reasons : [];
            if (Team && typeof Team.toMembershipRecord === "function") {
              const record = Team.toMembershipRecord(normalized);
              if (record) {
                record.opportunity_id = row.opportunity_id;
                record.source = "opportunity_team";
                return record;
              }
            }
            return { opportunity_id: row.opportunity_id, verification_status: "unverified", source: "opportunity_team" };
          },
          extractProducts: async (row) => ({
            complete: true,
            products: (productById[row.opportunity_id] || []).map((product) => ({ ...product })),
          }),
          onProgress: deps.onProgress,
        });
        if (cancelled) {
          interrupted = true;
          return { status: "stopped", ok: false, reason: "cancelled", result };
        }
        if (!result.complete) {
          interrupted = true;
          return { status: "partial", ok: false, reason: result.reason || "limited_or_incomplete_snapshot", result };
        }
        const payload = Popup.buildPayload({
          result,
          observed_filters: input.observedFilters,
          periods: Cadence.REQUESTED_QUARTERS.map((quarter) => ({
            relative_label: quarter,
            actual_label: null,
            mapping_verified: false,
          })),
          source_mode: "synthetic",
          employee_configuration_fingerprint: input.employeeFingerprint,
          collection_id: input.collectionId,
          discovered_opportunities: result.diagnostics && result.diagnostics.discovered_opportunities,
          product_pages_checked: result.diagnostics && result.diagnostics.product_pages_checked,
        }, Cadence, Opportunity);
        const validation = Popup.validatePayload(payload);
        if (!validation.ok) return { status: "failed", ok: false, reason: validation.reason, result };
        const submission = await submitPayload(payload, input.pairingCredential, deps.fetchImpl || deps.fetch, { retries: 2 });
        return { status: "completed", ok: true, receiver: submission, payload_id: payload.metadata.collection_id, result };
      } catch (error) {
        interrupted = true;
        return { status: "failed", ok: false, reason: error && error.message ? error.message : "fixture_execution_failed" };
      } finally {
        active = false;
      }
    }

    return { runFixture, cancel, isActive: () => active, wasInterrupted: () => interrupted };
  }

  return { gateProduction, gateFixture, submitPayload, createController, FICTIONAL_ORIGIN, RECEIVER_URL };
});
