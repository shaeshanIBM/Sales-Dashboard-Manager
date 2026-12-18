// IBM Consulting Cadence navigation, filter verification and collection orchestration.
// This module contains configurable, fixture-first DOM helpers and pure orchestration logic.
// It deliberately has no production selector defaults and is not wired to live tabs yet.
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SFCadenceCollect = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const REQUESTED_QUARTERS = ["NQ", "NQ+1", "NQ+2", "NQ+3"];

  const DEFAULT_CONFIG = Object.freeze({
    cadenceLinkLabels: ["IBM Consulting Cadence", "Consulting Cadence"],
    consMarketLabel: "IBM Cons Market",
    offeringMarketLabel: "Offering Market",
    quarterLabel: "Quarter",
    consMarketValue: "CAN BU",
    offeringMarketValue: "Cybersecurity",
    quarterValues: REQUESTED_QUARTERS,
    approvedOriginOnly: true,
  });

  const normalizeText = (value) => String(value == null ? "" : value).replace(/[\u00a0\s]+/g, " ").trim();
  const normalizeLower = (value) => normalizeText(value).toLowerCase();

  function normalizeQuarter(value) {
    const m = normalizeText(value).match(/^NQ(?:\s*\+\s*(\d+))?$/i);
    if (!m) return null;
    return m[1] ? `NQ+${Number(m[1])}` : "NQ";
  }

  function mergeConfig(input) {
    const cfg = Object.assign({}, DEFAULT_CONFIG, input || {});
    cfg.quarterValues = (cfg.quarterValues || REQUESTED_QUARTERS).map(normalizeQuarter).filter(Boolean);
    return cfg;
  }

  function validateConfig(config) {
    const cfg = mergeConfig(config);
    const errors = [];
    if (!cfg.cadenceLinkLabels || cfg.cadenceLinkLabels.length === 0) errors.push("cadence_link_labels_missing");
    if (cfg.consMarketValue !== "CAN BU") errors.push("unsupported_cons_market_request");
    if (cfg.offeringMarketValue !== "Cybersecurity") errors.push("unsupported_offering_market_request");
    if (JSON.stringify(cfg.quarterValues) !== JSON.stringify(REQUESTED_QUARTERS)) errors.push("rolling_quarters_must_be_nq_through_nq_plus_3");
    return { ok: errors.length === 0, errors, config: cfg };
  }

  function locateCadenceLink(document, scopeInput, configInput) {
    const config = mergeConfig(configInput);
    if (!document || typeof document.querySelectorAll !== "function") return { ok: false, reason: "document_unavailable" };
    let approvedOrigin = null;
    try {
      if (scopeInput && scopeInput.approvedOrigin) approvedOrigin = new URL(scopeInput.approvedOrigin).origin;
    } catch (_) {}
    const candidates = [];
    document.querySelectorAll("a, button, [role='link'], [role='button'], [aria-label]").forEach((control) => {
      const label = normalizeText(control.getAttribute && (control.getAttribute("aria-label") || control.textContent));
      const lower = normalizeLower(label);
      if (!config.cadenceLinkLabels.some((x) => lower.indexOf(normalizeLower(x)) >= 0)) return;
      const href = control.tagName === "A" ? control.getAttribute("href") : null;
      let absolute = href || null;
      try { if (href) absolute = new URL(href, document.baseURI || (document.defaultView && document.defaultView.location ? document.defaultView.location.href : "https://fictional.invalid/")).href; } catch (_) { absolute = null; }
      if (href && approvedOrigin) {
        try { if (new URL(absolute).origin !== approvedOrigin) return; } catch (_) { return; }
      }
      candidates.push({ control, label, href: absolute });
    });
    if (candidates.length !== 1) return { ok: false, reason: candidates.length ? "ambiguous_cadence_navigation" : "cadence_navigation_link_not_found", candidates: candidates.length };
    return { ok: true, label: candidates[0].label, href: candidates[0].href, control: candidates[0].control };
  }

  function readSelectedState(control) {
    if (!control) return null;
    const tag = (control.tagName || "").toLowerCase();
    if (tag === "select") {
      const selected = Array.from(control.options || []).filter((o) => o.selected).map((o) => normalizeText(o.textContent));
      return selected.length <= 1 ? (selected[0] || null) : selected;
    }
    const checked = control.checked;
    const pressed = control.getAttribute && control.getAttribute("aria-pressed");
    const selected = control.getAttribute && (control.getAttribute("aria-selected") || control.getAttribute("data-selected"));
    if (checked === true) return normalizeText(control.textContent || control.value || control.getAttribute("aria-label") || "selected");
    if (pressed === "true" || selected === "true") return normalizeText(control.textContent || control.value || control.getAttribute("aria-label") || "selected");
    return null;
  }

  function observeCadenceFilters(document, configInput) {
    if (!document || typeof document.querySelectorAll !== "function") return { ibm_cons_market: null, offering_market: null, quarters: [], additional_filters: [], observed: false };
    const cfg = mergeConfig(configInput);
    const text = normalizeText(document.body ? document.body.innerText : "");
    let cons = null;
    let offering = null;
    const controls = [];
    document.querySelectorAll("select, input, button, [role='option'], [role='checkbox'], [role='radio'], [aria-label], [data-filter-key]").forEach((c) => {
      controls.push(c);
      const key = c.getAttribute && (c.getAttribute("data-filter-key") || c.getAttribute("name") || "");
      const associatedLabel = c.labels && c.labels.length ? c.labels[0].textContent : "";
      const label = normalizeText(c.getAttribute && (c.getAttribute("aria-label") || associatedLabel) || c.textContent);
      const lowerKey = normalizeLower(key);
      const lowerLabel = normalizeLower(label);
      const state = readSelectedState(c);
      if (state && (lowerKey.indexOf("cons_market") >= 0 || lowerKey.indexOf("consmarket") >= 0 || lowerLabel.indexOf(normalizeLower(cfg.consMarketLabel)) >= 0)) cons = Array.isArray(state) ? state : normalizeText(state);
      if (state && (lowerKey.indexOf("offering_market") >= 0 || lowerKey.indexOf("offeringmarket") >= 0 || lowerLabel.indexOf(normalizeLower(cfg.offeringMarketLabel)) >= 0)) offering = Array.isArray(state) ? state : normalizeText(state);
    });

    // Marker API for fictional fixtures and future adapters; unrecognised values are not invented.
    const marker = (key) => document.querySelector && document.querySelector(`[data-cadence-observed="${key}"]`);
    const markerText = (key) => { const m = marker(key); return m ? normalizeText(m.textContent) : null; };
    cons = markerText("ibm_cons_market") || cons;
    offering = markerText("offering_market") || offering;

    const quarters = [];
    document.querySelectorAll("[data-quarter], [data-cadence-quarter], [aria-selected='true'], [aria-pressed='true']").forEach((c) => {
      const raw = c.getAttribute && (c.getAttribute("data-quarter") || c.getAttribute("data-cadence-quarter") || c.textContent);
      const q = normalizeQuarter(raw);
      if (q && quarters.indexOf(q) < 0) quarters.push(q);
    });
    const quarterMarker = marker("quarters");
    if (quarterMarker) {
      quarters.splice(0, quarters.length);
      quarterMarker.textContent.split(/[,|]/).map(normalizeQuarter).filter(Boolean).forEach((q) => { if (quarters.indexOf(q) < 0) quarters.push(q); });
    }

    const additional = [];
    document.querySelectorAll("[data-active-filter]").forEach((c) => {
      const v = normalizeText(c.textContent || c.getAttribute("data-active-filter"));
      if (v) additional.push(v);
    });

    return {
      ibm_cons_market: cons,
      offering_market: offering,
      quarters,
      additional_filters: additional,
      observed: !!(cons || offering || quarters.length || additional.length),
      visible_text_present: !!text,
    };
  }

  function verifyRequestedFilters(requestedInput, observedInput) {
    const requested = {
      ibm_cons_market: normalizeText(requestedInput && requestedInput.ibm_cons_market || "CAN BU"),
      offering_market: normalizeText(requestedInput && requestedInput.offering_market || "Cybersecurity"),
      relative_quarters: (requestedInput && requestedInput.relative_quarters || REQUESTED_QUARTERS).map(normalizeQuarter).filter(Boolean),
    };
    const observed = observedInput || {};
    const mismatches = [];
    if (!observed.ibm_cons_market) mismatches.push("ibm_cons_market_unobserved");
    else if (normalizeLower(observed.ibm_cons_market) !== normalizeLower(requested.ibm_cons_market)) mismatches.push("ibm_cons_market_mismatch");
    if (!observed.offering_market) mismatches.push("offering_market_unobserved");
    else if (normalizeLower(observed.offering_market) !== normalizeLower(requested.offering_market)) mismatches.push("offering_market_mismatch");
    const qSeen = (observed.quarters || []).map(normalizeQuarter).filter(Boolean);
    if (!qSeen.length) mismatches.push("quarters_unobserved");
    else {
      const missing = requested.relative_quarters.filter((q) => qSeen.indexOf(q) < 0);
      const extra = qSeen.filter((q) => requested.relative_quarters.indexOf(q) < 0);
      if (missing.length) mismatches.push("quarters_missing:" + missing.join(","));
      if (extra.length) mismatches.push("quarters_extra:" + extra.join(","));
    }
    const unobservedCount = mismatches.filter((x) => /unobserved/.test(x)).length;
    const mismatchCount = mismatches.length - unobservedCount;
    const status = mismatches.length === 0 ? "verified" : unobservedCount === mismatches.length ? "unverified" : "mismatch";
    return { status, mismatches, mismatch_count: mismatchCount, unobserved_count: unobservedCount, requested, observed: observed };
  }

  function tableSignature(document) {
    if (!document) return null;
    const table = document.querySelector("table[aria-label*='Opportunity' i], table[data-cadence-opportunities], table");
    if (!table) return null;
    const rows = Array.from(table.querySelectorAll("tbody tr")).slice(0, 20).map((tr) => normalizeText(tr.textContent));
    return JSON.stringify({ text: rows.join("|"), count: table.querySelectorAll("tbody tr").length });
  }

  function verifyTableRefreshed(document, beforeSignature, afterSignature) {
    const before = beforeSignature || null;
    const after = afterSignature || tableSignature(document);
    const loading = !!(document && document.querySelector("[aria-busy='true'], .slds-spinner, [data-loading='true']"));
    if (loading) return { refreshed: false, stale: false, reason: "table_still_loading" };
    if (!after) return { refreshed: false, stale: false, reason: "cadence_table_not_observed" };
    if (before && before === after) return { refreshed: false, stale: true, reason: "table_signature_unchanged" };
    return { refreshed: true, stale: false, reason: "table_signature_changed_or_initial_read" };
  }

  function planQuarterCollection(mode, requestedInput) {
    const quarters = (requestedInput || REQUESTED_QUARTERS).map(normalizeQuarter).filter(Boolean);
    if (mode === "simultaneous") return { mode, periods: [{ relative_quarters: quarters.slice(), independent: false }] };
    if (mode === "exclusive") return { mode, periods: quarters.map((q) => ({ relative_quarters: [q], independent: true })) };
    return { mode: "manual", periods: quarters.map((q) => ({ relative_quarters: [q], independent: true, manual: true })) };
  }

  function deduplicateAndMerge(rows) {
    const map = new Map();
    const conflicts = [];
    (rows || []).forEach((row) => {
      const id = row && row.opportunity_id;
      if (!id) return;
      if (!map.has(id)) {
        map.set(id, Object.assign({}, row, { collection_periods: [] }));
      }
      const existing = map.get(id);
      const periods = row.collection_periods || (row.collection_period ? [row.collection_period] : []);
      periods.forEach((period) => { if (period && existing.collection_periods.indexOf(period) < 0) existing.collection_periods.push(period); });
      if (existing.original_amount != null && row.original_amount != null && Number(existing.original_amount) !== Number(row.original_amount)) {
        conflicts.push({ opportunity_id: id, field: "original_amount", values: [existing.original_amount, row.original_amount] });
      }
      if (existing.account_id && row.account_id && existing.account_id !== row.account_id) {
        conflicts.push({ opportunity_id: id, field: "account_id", values: [existing.account_id, row.account_id] });
      }
    });
    return { rows: Array.from(map.values()), conflicts };
  }

  function createOpportunityCache() {
    const verified = new Map();
    const observed = new Map();
    return {
      get(id) { return verified.has(id) ? verified.get(id) : null; },
      setVerified(id, result) { verified.set(id, result); },
      setObserved(id, result) { observed.set(id, result); },
      hasVerified(id) { return verified.has(id); },
      size() { return verified.size + observed.size; },
    };
  }

  async function runWithBoundedRetries(operation, retries, delayMs) {
    let lastError = null;
    for (let attempt = 0; attempt <= retries; attempt++) {
      try { return await operation(attempt); } catch (e) { lastError = e; }
      if (attempt < retries && delayMs) await new Promise((resolve) => setTimeout(resolve, delayMs));
    }
    throw lastError || new Error("operation_failed");
  }

  async function orchestrate(options) {
    const opts = options || {};
    const progress = {
      completed_quarters: [], discovered_opportunities: 0, unique_opportunities: 0,
      opportunity_teams_checked: 0, matching_opportunities: 0,
      verified_unrelated_opportunities: 0, unverified_opportunities: 0,
      product_pages_checked: 0, product_lines_extracted: 0, extraction_failures: 0,
    };
    const notify = (stage, status, completeness, message) => {
      if (typeof opts.onProgress !== "function") return;
      try {
        opts.onProgress(Object.assign({
          stage, status, completeness, message,
          required_quarters: REQUESTED_QUARTERS.slice(),
          completed_quarters: progress.completed_quarters.slice(),
        }, progress));
      } catch (_) {}
    };
    if (!opts.scope || opts.scope.confirmedByUser !== true) return { status: "failed", complete: false, cancellations: [], reason: "explicit_user_confirmation_required", memberships: [], products: [], diagnostics: { unresolved_opportunity_ids: [] } };
    if (!opts.collectOpportunityTeam || !opts.extractOpportunityTable) return { status: "failed", complete: false, reason: "required_extractors_missing", memberships: [], products: [], diagnostics: { unresolved_opportunity_ids: [] } };
    const cache = createOpportunityCache();
    const memberships = [];
    const products = [];
    const diagnostics = { unresolved_opportunity_ids: [], period_results: [], conflicts: [], cancellations: [] };
    let cancelled = false;
    const cancel = () => { cancelled = true; diagnostics.cancellations.push("user_cancelled"); };
    const periodPlan = opts.periodPlan || planQuarterCollection(opts.quarterMode || "simultaneous", opts.requestedQuarters);
    const mergedRows = [];
    notify("Quarter collection", "running", "incomplete", "Reading requested Cadence periods.");

    for (const period of periodPlan.periods) {
      if (cancelled || (opts.cancelRequested && opts.cancelRequested())) {
        cancel();
        notify("Stopped", "stopped", "incomplete", "Collection stopped before all periods completed.");
        break;
      }
      const periodLabel = period.relative_quarters.length === 1 ? period.relative_quarters[0] : period.relative_quarters.join("+");
      try {
        const extraction = await runWithBoundedRetries(() => opts.extractOpportunityTable(period.relative_quarters), opts.retries || 0, opts.retryDelayMs || 250);
        progress.discovered_opportunities += (extraction.rows || []).length;
        if (!extraction.complete) diagnostics.period_results.push({ period: periodLabel, relative_quarters: period.relative_quarters.slice(), status: "incomplete", reasons: extraction.reasons || [] });
        else {
          diagnostics.period_results.push({ period: periodLabel, relative_quarters: period.relative_quarters.slice(), status: "complete", reasons: [] });
          period.relative_quarters.forEach((quarter) => { if (progress.completed_quarters.indexOf(quarter) < 0) progress.completed_quarters.push(quarter); });
        }
        (extraction.rows || []).forEach((row) => mergedRows.push(Object.assign({}, row, { collection_periods: period.relative_quarters.slice(), collection_period: periodLabel })));
        notify("Quarter collection", "running", "incomplete", "Cadence period checked.");
      } catch (e) {
        diagnostics.period_results.push({ period: periodLabel, relative_quarters: period.relative_quarters.slice(), status: "failed", reasons: ["period_extraction_failed"] });
        progress.extraction_failures++;
        notify("Quarter collection", "running", "incomplete", "A Cadence period could not be checked.");
      }
    }

    const merged = deduplicateAndMerge(mergedRows);
    progress.unique_opportunities = merged.rows.length;
    diagnostics.conflicts = merged.conflicts;
    if (cancelled) {
      notify("Stopped", "stopped", "incomplete", "Collection stopped. This run is incomplete.");
      return { status: "failed", complete: false, reason: "cancelled", rows: merged.rows, memberships, products, diagnostics };
    }

    for (const row of merged.rows) {
      if (cancelled || (opts.cancelRequested && opts.cancelRequested())) {
        cancel();
        notify("Stopped", "stopped", "incomplete", "Collection stopped. This run is incomplete.");
        break;
      }
      const id = row.opportunity_id;
      if (!id) continue;
      let teamResult = cache.get(id);
      if (!teamResult) {
        try {
          teamResult = await runWithBoundedRetries(() => opts.collectOpportunityTeam(row), opts.retries || 0, opts.retryDelayMs || 250);
          if (teamResult && (teamResult.status === "complete_verified" || teamResult.status === "empty_verified")) cache.setVerified(id, teamResult);
          else cache.setObserved(id, teamResult);
        } catch (e) {
          teamResult = { status: "timeout", diagnostics: { error: String(e && e.message ? e.message : e) } };
          cache.setObserved(id, teamResult);
          progress.extraction_failures++;
        }
      }
      const record = opts.membershipRecord ? opts.membershipRecord(teamResult, row) : teamResult;
      if (record) memberships.push(record);
      progress.opportunity_teams_checked++;
      const membershipStatus = record && record.verification_status;
      if (membershipStatus === "verified_matched") progress.matching_opportunities++;
      else if (membershipStatus === "verified_no_match" || membershipStatus === "verified_empty") progress.verified_unrelated_opportunities++;
      else progress.unverified_opportunities++;
      notify("Opportunity Team verification", "running", "incomplete", "Opportunity Team check recorded.");

      const matched = record && (record.verification_status === "verified_matched" || record.status === "complete_verified");
      if (matched && opts.extractProducts) {
        progress.product_pages_checked++;
        notify("Product extraction", "running", "incomplete", "Checking a matched opportunity's product page.");
        try {
          const extracted = await runWithBoundedRetries(() => opts.extractProducts(row), opts.retries || 0, opts.retryDelayMs || 250);
          (extracted.products || []).forEach((product) => products.push(Object.assign({}, product, { opportunity_id: id })));
          progress.product_lines_extracted += (extracted.products || []).length;
          if (!extracted.complete) {
            diagnostics.unresolved_opportunity_ids.push(id);
            progress.extraction_failures++;
          }
        } catch (e) {
          products.push({ opportunity_id: id, extraction_status: "failed", original_amount: null, original_currency: null, cad_amount: null, diagnostics: String(e && e.message ? e.message : e) });
          progress.extraction_failures++;
        }
      }
      if (record && record.verification_status && record.verification_status !== "verified_matched" && record.verification_status !== "verified_no_match") {
        diagnostics.unresolved_opportunity_ids.push(id);
      }
    }

    if (cancelled) {
      notify("Stopped", "stopped", "incomplete", "Collection stopped. This run is incomplete.");
      return { status: "failed", complete: false, reason: "cancelled", rows: merged.rows, memberships, products, diagnostics };
    }
    const periodFailed = diagnostics.period_results.some((p) => p.status !== "complete");
    const teamFailed = diagnostics.unresolved_opportunity_ids.length > 0;
    const status = periodFailed || teamFailed || merged.conflicts.length ? "partial" : "complete";
    notify(status === "complete" ? "Complete" : "Partial collection", status === "complete" ? "completed" : "partial",
      status === "complete" ? "complete" : "incomplete", status === "complete" ? "All requested collection checks completed." : "Collection ended with unresolved checks.");
    return { status, complete: status === "complete", rows: merged.rows, memberships, products, diagnostics, cancel };
  }

  return {
    DEFAULT_CONFIG,
    REQUESTED_QUARTERS,
    mergeConfig,
    validateConfig,
    normalizeQuarter,
    locateCadenceLink,
    observeCadenceFilters,
    verifyRequestedFilters,
    tableSignature,
    verifyTableRefreshed,
    planQuarterCollection,
    deduplicateAndMerge,
    createOpportunityCache,
    orchestrate,
  };
});
