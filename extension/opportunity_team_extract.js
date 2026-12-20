// Opportunity Team extraction (Milestone 5.2R).
//
// Reads the *visible* Opportunity Team of ONE opportunity from the DOM and decides, for that opportunity only,
// whether any configured employee is a member. Authoritative membership source: the opportunity's own Opportunity
// Team (never the Account Team, the owner, or sibling opportunities).
//
// NOTHING HERE IS A VERIFIED IBM SALES CLOUD FACT. The Opportunity Team control, related-list URL and table markup are
// not yet known. Every label, header name, message pattern and selector below is a CONFIGURABLE ASSUMPTION
// (DEFAULT_CONFIG) exercised only against fictional fixtures, to be replaced after approved live validation.
//
// Layers:
//   1. pure helpers (labels, identity, matching, verification mapping, payload record) - unit-tested in node;
//   2. extractOpportunityTeamOnPage: the opportunity page is already displayed in `document`. Confirms identity, finds
//      the control, opens the full list (in-page controls only), waits, reads (lazy loading / pagination) and decides;
//   3. collectOpportunityTeam: navigates with a configurable adapter, only to a verified opportunity hyperlink (or a
//      validated related-list link) on the approved origin, then runs layer 2. The adapter is supplied by the
//      orchestrator (M5.3R); no tab handling lives here.
//
// Privacy: only configured-employee matches are retained. Names, roles and ids of every other team member are read
// transiently in memory and dropped; the result carries counts only. Roles are display text, never sales credit.
(function (root, factory) {
  const isNode = typeof module !== "undefined" && module.exports;
  const Scope = isNode ? require("./collection_scope.js") : root.SFCollectionScope;
  const Extract = isNode ? require("./opportunity_extract.js") : root.SFOppExtract;
  const Match = isNode ? require("./employee_match.js") : root.SFEmployeeMatch;
  const api = factory(Scope, Extract, Match);
  if (isNode) module.exports = api;
  else root.SFOppTeamExtract = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (Scope, Extract, Match) {
  const { normalizeText, parsePageInfo, parseExpectedCount, assessCompleteness, makeDom, findScroller, sleep, HEADING_SEL } = Extract;

  // ------------------------------------------------------------------------------------------ configuration
  // ALL VALUES ARE UNVERIFIED ASSUMPTIONS. Override through the `config` argument; strings are compiled case-insensitively.
  const DEFAULT_CONFIG = Object.freeze({
    teamLabels: ["opportunity team", "opportunity team members"],
    viewAllLabels: ["view all"],
    nextLabels: ["next", "next page", "›", "»", ">"],
    memberHeaders: ["team member", "opportunity team member", "member", "user", "full name", "name"],
    roleHeaders: ["team role", "role"],
    accessDeniedPatterns: [
      "insufficient privileges",
      "you (?:do not|don't|dont) have (?:the )?(?:access|permission|privileges)",
      "access denied",
      "not authori[sz]ed to (?:view|access)",
    ],
    emptyPatterns: ["no items to display", "no records to display", "no records found", "no results found", "no team members"],
    // Optional extra restriction (regex source) applied to the path of a real related-list link before it is followed.
    relatedListPathPattern: null,
    // Page-level record markers; any visible marker holding a different record id contradicts the expected opportunity.
    identity: { markerSelector: "[data-recordid]:not(a):not(tr):not(td):not(th):not(li), [data-record-id]:not(a):not(tr):not(td):not(th):not(li)" },
    maxMembers: 1000,
  });

  function mergeConfig(config) {
    const c = config && typeof config === "object" ? config : {};
    const out = { ...DEFAULT_CONFIG, ...c, identity: { ...DEFAULT_CONFIG.identity, ...(c.identity || {}) } };
    const set = (list) => new Set(list.map((l) => normalizeText(l).toLowerCase()));
    out.accessDeniedRe = new RegExp(out.accessDeniedPatterns.join("|"), "i");
    out.emptyRe = new RegExp("\\b(?:" + out.emptyPatterns.join("|") + ")\\b", "i");
    out.teamSet = set(out.teamLabels);
    out.viewAllSet = set(out.viewAllLabels);
    out.nextSet = set(out.nextLabels);
    out.memberSet = set(out.memberHeaders);
    out.roleSet = set(out.roleHeaders);
    return out;
  }

  // ------------------------------------------------------------------------------------------ pure helpers
  const COUNT_SUFFIX = /\s*\(\s*(\d[\d,]*)\s*(\+)?\s*\)\s*$/;
  const lowerText = (s) => normalizeText(s).toLowerCase();

  // "Opportunity Team", "Opportunity Team (3)", "Opportunity Team (6+)" -> matches; "Opportunity Team History" does not.
  function labelMatches(label, set) {
    const t = lowerText(label).replace(COUNT_SUFFIX, "").trim();
    return !!t && set.has(t);
  }

  // Count shown in a heading "Opportunity Team (5)" -> { count, lowerBound } | null.
  function parseHeadingCount(label) {
    const m = normalizeText(label).match(COUNT_SUFFIX);
    return m ? { count: Number(m[1].replace(/,/g, "")), lowerBound: !!m[2] } : null;
  }

  const OPP_PREFIX = Scope.ID_PREFIX.Opportunity;

  function canonicalOpportunityId(raw) {
    const c = Scope.checkSalesforceId(raw);
    return c.id && c.id.indexOf(OPP_PREFIX) === 0 ? c.id : null;
  }

  // Record id of the opportunity a page URL points at: /lightning/r/... with exactly one opportunity id segment.
  // Returns { id, originOk, reason } (id null when the URL is not an opportunity record URL on the approved origin).
  function identityFromUrl(href, approvedOrigin) {
    let u;
    try {
      u = new URL(href);
    } catch (e) {
      return { id: null, originOk: false, reason: "url_unparseable" };
    }
    const originOk = u.origin === approvedOrigin;
    if (!originOk) return { id: null, originOk, reason: "url_origin_not_approved" };
    if (u.pathname.indexOf("/lightning/r/") !== 0) return { id: null, originOk, reason: "url_not_a_record_page" };
    const ids = u.pathname.split("/").map(canonicalOpportunityId).filter(Boolean);
    const unique = [...new Set(ids)];
    if (unique.length !== 1) return { id: null, originOk, reason: unique.length ? "url_names_several_opportunities" : "url_has_no_opportunity_id" };
    return { id: unique[0], originOk, reason: null };
  }

  // Related-list link that may be followed: same approved origin, https, no credentials, /lightning/r/ path that names the
  // expected opportunity, optionally restricted by config.relatedListPathPattern. Anything else is never followed.
  function validateRelatedListUrl(href, approvedOrigin, expectedId, pathPattern) {
    const rej = (reason) => ({ ok: false, reason });
    let u;
    try {
      u = new URL(href);
    } catch (e) {
      return rej("unparseable_url");
    }
    if (u.protocol !== "https:") return rej("scheme_not_allowed");
    if (u.username || u.password) return rej("credentials_in_url");
    if (u.origin !== approvedOrigin) return rej("origin_not_approved");
    const id = identityFromUrl(u.href, approvedOrigin);
    if (id.id !== expectedId) return rej(id.id ? "related_list_for_a_different_opportunity" : id.reason);
    if (pathPattern && !new RegExp(pathPattern).test(u.pathname)) return rej("path_not_allowed_by_configuration");
    return { ok: true, url: u.origin + u.pathname + u.search };
  }

  // Salesforce User id from a visible member link (/lightning/r/User/<id>/view or /lightning/r/<id>/view).
  function parseUserLink(href, approvedOrigin) {
    let u;
    try {
      u = new URL(href);
    } catch (e) {
      return null;
    }
    if (u.origin !== approvedOrigin) return null;
    const m = u.pathname.match(/^\/lightning\/r\/(?:User\/)?([A-Za-z0-9]{15}|[A-Za-z0-9]{18})\/view\/?$/);
    const c = m && Scope.checkSalesforceId(m[1]);
    return c && c.id && c.id.indexOf("005") === 0 ? c.id : null;
  }

  // Pure identity decision. evidence: { urlId, urlReason, markerIds: [raw], headings: [text] }.
  // The URL must name the expected opportunity; any contradicting marker or heading rejects it. Absence of markers or
  // headings is only a warning (their structure is unverified).
  function evaluateIdentity(evidence, expectedId, expectedName) {
    const reasons = [];
    const warnings = [];
    if (!evidence.urlId) reasons.push(evidence.urlReason || "url_identity_unavailable");
    else if (evidence.urlId !== expectedId) reasons.push("url_names_a_different_opportunity");
    const markers = (evidence.markerIds || []).map((m) => ({ raw: m, id: canonicalOpportunityId(m) }));
    if (markers.some((m) => m.id && m.id !== expectedId)) reasons.push("page_record_marker_names_a_different_opportunity");
    if (markers.some((m) => !m.id)) warnings.push("page_record_marker_unparseable");
    if (!markers.length) warnings.push("no_page_record_marker_found");
    if (expectedName) {
      const want = lowerText(expectedName);
      const heads = (evidence.headings || []).map(lowerText).filter(Boolean);
      if (!heads.length) warnings.push("opportunity_name_not_confirmed");
      else if (!heads.includes(want)) reasons.push("page_heading_names_a_different_opportunity");
    }
    return { ok: reasons.length === 0, reasons, warnings };
  }

  // Request = what the opportunity table extractor produced for ONE row: { opportunity_id, opportunity_url, expected_name? }.
  function validateRequest(request, approvedOrigin) {
    const r = request && typeof request === "object" ? request : {};
    const id = canonicalOpportunityId(r.opportunity_id);
    if (!id) return { ok: false, reason: "request_opportunity_id_invalid" };
    const link = Scope.parseRecordUrl(r.opportunity_url, approvedOrigin, "Opportunity");
    if (!link.ok) return { ok: false, reason: "request_hyperlink_not_verified:" + link.reason };
    if (link.id !== id) return { ok: false, reason: "request_hyperlink_names_a_different_opportunity" };
    return { ok: true, id, url: link.url, expectedName: typeof r.expected_name === "string" && r.expected_name.trim() ? r.expected_name.trim() : null };
  }

  // observedRows: [{ name, role, userId, truncated, idConflict }]. matcher: SFEmployeeMatch matcher.
  // Returns the configured-employee matches (unique per employee, ids sorted) and the row-level problems that make a
  // membership decision unsafe. Rows of other people are counted, never kept.
  function matchMembers(observedRows, matcher) {
    const byEmployee = new Map();
    const problems = { rows_without_name: 0, truncated_names: 0, member_identifier_conflicts: 0, configured_user_id_invalid: 0 };
    observedRows.forEach((r) => {
      if (!normalizeText(r.name)) {
        problems.rows_without_name++;
        return;
      }
      if (r.truncated) {
        problems.truncated_names++;
        return;
      }
      if (r.idConflict) {
        problems.member_identifier_conflicts++;
        return;
      }
      const emp = matcher.matchName(r.name);
      if (!emp) return;
      let confirmed = false;
      if (emp.salesforce_user_id) {
        const cfgId = Scope.checkSalesforceId(emp.salesforce_user_id).id;
        if (!cfgId) {
          problems.configured_user_id_invalid++;
          return;
        }
        if (r.userId) {
          if (r.userId !== cfgId) {
            problems.member_identifier_conflicts++;
            return;
          }
          confirmed = true;
        }
      }
      let m = byEmployee.get(emp.employee_id);
      if (!m) {
        m = { employee_id: emp.employee_id, name: normalizeText(r.name), role: null, user_id: null, user_id_confirmed: false };
        byEmployee.set(emp.employee_id, m);
      }
      const role = normalizeText(r.role);
      if (role) {
        const have = m.role ? m.role.split(" / ") : [];
        if (have.indexOf(role) < 0) m.role = have.concat(role).join(" / ");
      }
      if (r.userId && !m.user_id) m.user_id = r.userId;
      m.user_id_confirmed = m.user_id_confirmed || confirmed;
    });
    const matches = [...byEmployee.values()].sort((a, b) => (a.employee_id < b.employee_id ? -1 : a.employee_id > b.employee_id ? 1 : 0));
    const problemCount = Object.values(problems).reduce((a, b) => a + b, 0);
    return { matches, problems, problemCount };
  }

  // Extraction status -> dashboard MembershipVerificationStatus. Incomplete / unidentified / unreachable teams are NEVER
  // "verified_no_match".
  function verificationFor(status, matchCount) {
    switch (status) {
      case "complete_verified":
        return matchCount > 0 ? "verified_matched" : "verified_no_match";
      case "empty_verified":
        return "verified_empty";
      case "access_denied":
        return "access_denied";
      case "timeout":
        return "timeout";
      case "parsing_error":
        return "parsing_error";
      default:
        // incomplete, identity_mismatch, control_missing, navigation_required / blocked / failed,
        // scope_rejected, request_rejected, wrong_page_origin, configuration_error
        return "unverified";
    }
  }

  // The one record sent to the dashboard (schema 3.0 opportunity_memberships). Only verified_matched carries names
  // (the DISPLAYED names of the configured employees, so the dashboard can re-derive the match locally) and ids.
  function toMembershipRecord(result) {
    if (!result || !result.opportunity_id) return null;
    const granted = result.verification_status === "verified_matched";
    const matches = granted ? result.matches : [];
    const roles = {};
    matches.forEach((m) => {
      if (m.role) roles[m.employee_id] = m.role;
    });
    const rec = {
      opportunity_id: result.opportunity_id,
      raw_member_names: matches.map((m) => m.name),
      matched_employee_ids: matches.map((m) => m.employee_id),
      verification_status: result.verification_status,
      extracted_at: result.extracted_at,
      source: "opportunity_team",
      verification_evidence: {
        complete: result.complete === true,
        members_read: Number(result.diagnostics && result.diagnostics.members_read || 0),
        extraction_status: result.status,
      },
      diagnostics: "extraction=" + result.status + (result.reasons.length ? "; " + result.reasons.join(", ") : ""),
    };
    if (Object.keys(roles).length) rec.member_roles = roles;
    return rec;
  }

  function newResult(opportunityId) {
    return {
      schema: "opportunity-team-extract/1",
      opportunity_id: opportunityId || null,
      status: "request_rejected",
      verification_status: "unverified",
      complete: false,
      matched_employee_ids: [],
      matches: [],
      observed_employee_ids: [],
      reasons: [],
      warnings: [],
      identity: null,
      navigation: { required: false, next_url: null },
      source: "opportunity_team",
      extracted_at: new Date().toISOString(),
      diagnostics: {},
    };
  }

  function finish(result, status, reasons, extra) {
    const matches = (extra && extra.matches) || [];
    const verified = status === "complete_verified" || status === "empty_verified";
    return Object.assign(result, {
      status,
      complete: verified,
      reasons: (reasons || []).slice(),
      matches: verified ? matches : [],
      matched_employee_ids: verified ? matches.map((m) => m.employee_id) : [],
      // Positive observations in a list that could not be fully verified are diagnostics only; they grant nothing.
      observed_employee_ids: !verified && extra && extra.observed ? extra.observed : [],
      verification_status: verificationFor(status, verified ? matches.length : 0),
      extracted_at: new Date().toISOString(),
    });
  }

  // ------------------------------------------------------------------------------------------ DOM layer
  function makeScoped(doc, dom, cfg) {
    const ctl = "a, button, [role='button'], [role='link'], [role='tab'], [role='menuitem']";
    const isMain = (el) => el.matches("main, [role='main'], body");

    const controlLabel = (el) => normalizeText(el.getAttribute("aria-label") || el.getAttribute("title") || dom.visibleText(el));

    // Labels that name the card/section `a` (own aria-label plus visible headings inside it).
    const labelsOf = (a) => {
      const out = [];
      const own = normalizeText(a.getAttribute("aria-label"));
      if (own) out.push(own);
      [...a.querySelectorAll(HEADING_SEL)].filter((h) => dom.isVisible(h)).forEach((h) => out.push(dom.visibleText(h)));
      return out;
    };

    // The first ancestor that names itself decides which card an element belongs to ("page level" when none before <main>).
    const cardOf = (el) => {
      for (let a = el.parentElement; a; a = a.parentElement) {
        if (isMain(a)) return { pageLevel: true, card: a, labels: [] };
        const labels = labelsOf(a);
        if (labels.length) return { pageLevel: false, card: a, labels };
      }
      return { pageLevel: true, card: doc.body, labels: [] };
    };
    const isTeamCard = (c) => c.labels.some((l) => labelMatches(l, cfg.teamSet));

    // Smallest ancestor of the table that names the Opportunity Team; <main> when only the table's own label does.
    const containerOf = (table) => {
      for (let a = table.parentElement; a; a = a.parentElement) {
        if (isMain(a)) return a;
        if (labelsOf(a).some((l) => labelMatches(l, cfg.teamSet))) return a;
      }
      return doc.body;
    };

    // True when `el` (inside `container`) belongs to a card that does not hold the table and is not the Opportunity Team.
    const inForeignCard = (el, table, container) => {
      for (let a = el.parentElement; a && a !== container; a = a.parentElement) {
        if (a.contains(table)) return false;
        const labels = labelsOf(a);
        if (labels.length && !labels.some((l) => labelMatches(l, cfg.teamSet))) return true;
      }
      return false;
    };

    const leafTexts = (container, table) =>
      [...container.querySelectorAll("*")]
        .filter((e) => !table.contains(e) && e.children.length <= 2 && dom.isVisible(e) && !inForeignCard(e, table, container))
        .map((e) => dom.visibleText(e))
        .filter((t) => t && t.length <= 160);

    const visibleControls = (scope) => [...scope.querySelectorAll(ctl)].filter((c) => dom.isVisible(c));

    const columnsOf = (labels) => {
      let memberCol;
      let roleCol;
      labels.forEach((l, i) => {
        const t = lowerText(l);
        if (memberCol === undefined && cfg.memberSet.has(t)) memberCol = i;
        if (roleCol === undefined && cfg.roleSet.has(t)) roleCol = i;
      });
      return { memberCol, roleCol };
    };

    // Visible tables labelled as the Opportunity Team. Hidden (stale / previously visited) tables are ignored.
    const teamTables = () => {
      const all = [...doc.querySelectorAll("table")];
      const visible = all.filter((t) => dom.isVisible(t));
      const out = [];
      visible.forEach((table) => {
        const labelled = dom.ownLabels(table).some((l) => labelMatches(l, cfg.teamSet)) || isTeamCard(cardOf(table));
        if (!labelled) return;
        const labels = dom.headerLabels(table);
        out.push({ table, labels, ...columnsOf(labels) });
      });
      return { tables: out, hiddenIgnored: all.length - visible.length };
    };

    // "View All" controls in the table's own card: their presence means the table is only a preview of the list.
    const viewAllIn = (table) => {
      const card = cardOf(table);
      if (card.pageLevel) return [];
      return visibleControls(card.card).filter((c) => !table.contains(c) && !inForeignCard(c, table, card.card) && cfg.viewAllSet.has(lowerText(controlLabel(c))));
    };

    // Controls that open the Opportunity Team when no team table is visible.
    const findControls = () => {
      const all = visibleControls(doc).filter((c) => !c.closest("table"));
      const viewAll = all.filter((c) => {
        if (!cfg.viewAllSet.has(lowerText(controlLabel(c)))) return false;
        const card = cardOf(c);
        return !card.pageLevel && isTeamCard(card);
      });
      const labelled = all.filter((c) => labelMatches(controlLabel(c), cfg.teamSet));
      const chosen = viewAll.length ? viewAll : labelled;
      const seen = new Set();
      const distinct = chosen.filter((c, i) => {
        const real = c.tagName === "A" && c.getAttribute("href") && c.getAttribute("href") !== "#";
        const key = real ? "href:" + c.href : "el:" + i;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      });
      return { controls: distinct, kind: viewAll.length ? "view_all" : "team_control" };
    };

    const leafMessages = (re) =>
      [...doc.querySelectorAll("div, span, p, h1, h2, h3, li, lightning-formatted-text")].filter((e) => e.children.length === 0 && dom.isVisible(e) && re.test(normalizeText(e.textContent)));

    const findDenied = () =>
      leafMessages(cfg.accessDeniedRe).find((e) => {
        const c = cardOf(e);
        return c.pageLevel || isTeamCard(c);
      });

    const pageHasTeamHeading = () => [...doc.querySelectorAll(HEADING_SEL)].some((h) => dom.isVisible(h) && labelMatches(dom.visibleText(h), cfg.teamSet));

    const findEmpty = () => {
      const msgs = leafMessages(cfg.emptyRe);
      const inTeamCard = msgs.filter((e) => {
        const c = cardOf(e);
        return !c.pageLevel && isTeamCard(c);
      });
      if (inTeamCard.length) return true;
      return msgs.filter((e) => cardOf(e).pageLevel).length === 1 && pageHasTeamHeading();
    };

    // Item-count evidence limited to the Opportunity Team's own container (other cards' counts are ignored).
    const expectedCount = (container, table) => {
      let text = null;
      leafTexts(container, table).forEach((t) => {
        if (text || parsePageInfo(t)) return;
        text = parseExpectedCount(t);
      });
      const heading = labelsOf(container).filter((l) => labelMatches(l, cfg.teamSet)).map(parseHeadingCount).find(Boolean) || null;
      return { text, heading };
    };

    const paging = (container, table) => {
      const info = leafTexts(container, table).map(parsePageInfo).find(Boolean) || null;
      const control = visibleControls(container).find((c) => !table.contains(c) && !inForeignCard(c, table, container) && cfg.nextSet.has(lowerText(controlLabel(c))));
      const disabled = (c) => c.disabled || c.getAttribute("aria-disabled") === "true" || c.classList.contains("slds-is-disabled");
      let hasNext = false;
      let nextControlMissing = false;
      if (control) hasNext = !disabled(control);
      else if (info && info.current < info.total) {
        hasNext = true;
        nextControlMissing = true;
      }
      return { present: !!control || !!info, hasNext, nextControlMissing, control: control && hasNext ? control : null, info };
    };

    return { controlLabel, containerOf, teamTables, viewAllIn, findControls, findDenied, findEmpty, expectedCount, paging };
  }

  function readIdentityEvidence(doc, dom, cfg, currentUrl, approvedOrigin) {
    const fromUrl = identityFromUrl(currentUrl, approvedOrigin);
    const shown = (e) => !e.closest("[hidden], [aria-hidden='true']") && e.getClientRects().length > 0;
    const markerIds = [];
    [...doc.querySelectorAll(cfg.identity.markerSelector)].filter(shown).forEach((e) => {
      const v = e.getAttribute("data-recordid") || e.getAttribute("data-record-id");
      if (v) markerIds.push(v);
    });
    const headings = [...doc.querySelectorAll("h1, [role='heading'][aria-level='1'], .slds-page-header__title")]
      .filter((h) => dom.isVisible(h))
      .map((h) => normalizeText(h.getAttribute("title") || dom.visibleText(h)));
    return { urlId: fromUrl.id, urlReason: fromUrl.reason, markerIds, headings };
  }

  function readMemberRows(dom, table, cols, approvedOrigin) {
    const rows = [];
    dom.bodyRows(table).forEach((tr) => {
      const obs = dom.readObservation(tr);
      if (!dom.isDataObservation(obs)) return;
      const cell = obs.cells[cols.memberCol];
      const roleCell = cols.roleCol !== undefined ? obs.cells[cols.roleCol] : null;
      const ids = new Set();
      ((cell && cell.links) || []).forEach((l) => {
        const fromHref = parseUserLink(l.href, approvedOrigin);
        if (fromHref) ids.add(fromHref);
        if (l.recordId) {
          const c = Scope.checkSalesforceId(l.recordId);
          if (c.id && c.id.indexOf("005") === 0) ids.add(c.id);
        }
      });
      rows.push({
        name: cell ? cell.text : "",
        truncated: !!(cell && cell.truncated),
        role: roleCell ? roleCell.text : "",
        userId: ids.size === 1 ? [...ids][0] : null,
        idConflict: ids.size > 1,
        key: obs.cells.map((c) => c.text).join("\u0001") + "\u0002" + [...ids].join(","),
      });
    });
    return rows;
  }

  // ------------------------------------------------------------------------------------------ layer 2
  // request: { opportunity_id, opportunity_url, expected_name? }   scopeInput: SFCollectionScope.validateScope input
  // config: see DEFAULT_CONFIG plus `employees` (configured employees: employee_id, display_name, aliases, salesforce_user_id)
  // opts (orchestrator / tests): document, pageOrigin, currentUrl | getCurrentUrl, matcher, timing, followPagination, maxRounds
  async function extractOpportunityTeamOnPage(request, scopeInput, config, opts) {
    opts = opts || {};
    const cfg = mergeConfig(config);
    const timing = Object.assign({ settleMs: 700, loadWaitMs: 15000, tableWaitMs: 15000 }, opts.timing || {});
    const rawId = request && typeof request === "object" ? request.opportunity_id : null;
    const result = newResult(canonicalOpportunityId(rawId));
    const stop = (status, reasons, extra) => finish(result, status, reasons, extra);

    const pre = Scope.validateScope(scopeInput);
    if (!pre.ok) return stop("scope_rejected", pre.errors);
    const scope = pre.scope;
    const req = validateRequest(request, scope.approvedOrigin);
    if (!req.ok) return stop("request_rejected", [req.reason]);
    let matcher = opts.matcher;
    if (!matcher) {
      try {
        matcher = Match.createMatcher(config && config.employees);
      } catch (e) {
        return stop("configuration_error", ["employee_configuration_invalid"]);
      }
    }
    if (!matcher.employees.length) return stop("configuration_error", ["no_configured_employees"]);
    const doc = opts.document || document;
    const pageOrigin = opts.pageOrigin || doc.defaultView.location.origin;
    if (pageOrigin !== scope.approvedOrigin) return stop("wrong_page_origin", ["page_origin_is_not_the_approved_origin"]);
    const getUrl = () => (typeof opts.getCurrentUrl === "function" ? opts.getCurrentUrl() : opts.currentUrl || doc.defaultView.location.href);

    const started = Date.now();
    const deadline = started + scope.maxMinutes * 60000;
    const dom = makeDom(doc);
    const sc = makeScoped(doc, dom, cfg);
    const diag = result.diagnostics;
    diag.pages_visited = 0;
    diag.members_read = 0;
    diag.hidden_tables_ignored = 0;
    diag.opened_via = "already_list";

    const checkIdentity = () => {
      const ev = readIdentityEvidence(doc, dom, cfg, getUrl(), scope.approvedOrigin);
      const verdict = evaluateIdentity(ev, req.id, req.expectedName);
      result.identity = { confirmed: verdict.ok, url_record_id: ev.urlId, marker_count: ev.markerIds.length, name_checked: !!req.expectedName };
      verdict.warnings.forEach((w) => result.warnings.indexOf(w) < 0 && result.warnings.push(w));
      return verdict;
    };

    // 1. the page must have settled and must be the expected opportunity BEFORE anything is read or clicked
    const settleUntil = Date.now() + timing.loadWaitMs;
    while (dom.isLoading() && Date.now() < settleUntil) await sleep(Math.min(250, timing.settleMs));
    if (dom.isLoading()) return stop("timeout", ["page_still_loading"]);
    const id1 = checkIdentity();
    if (!id1.ok) return stop("identity_mismatch", id1.reasons);

    // 2. find the full Opportunity Team list (opening it through an in-page control when needed)
    let clicked = false;
    let state;
    let waitUntil = Date.now() + timing.tableWaitMs;
    for (;;) {
      const { tables, hiddenIgnored } = sc.teamTables();
      diag.hidden_tables_ignored = hiddenIgnored;
      const readable = tables.filter((t) => t.memberCol !== undefined);
      const unreadable = tables.filter((t) => t.memberCol === undefined);
      if (readable.length > 1) return stop("parsing_error", ["ambiguous_opportunity_team_tables"]);
      if (readable.length === 1) {
        const views = sc.viewAllIn(readable[0].table);
        if (!views.length) {
          state = { kind: "list", ...readable[0] };
          break;
        }
        if (views.length > 1) return stop("parsing_error", ["ambiguous_opportunity_team_controls"]);
        state = { kind: "preview", control: views[0] };
      } else if (unreadable.length) {
        return stop("parsing_error", ["opportunity_team_table_has_no_recognised_member_column"]);
      } else if (dom.isLoading()) {
        state = { kind: "loading" };
      } else if (sc.findDenied()) {
        return stop("access_denied", ["access_denied_message_displayed"]);
      } else if (sc.findEmpty()) {
        return stop("empty_verified", ["empty_message_under_opportunity_team"], { matches: [] });
      } else {
        const found = sc.findControls();
        if (found.controls.length > 1) return stop("parsing_error", ["ambiguous_opportunity_team_controls"]);
        state = found.controls.length ? { kind: "control", control: found.controls[0], via: found.kind } : { kind: "none" };
      }

      if ((state.kind === "preview" || state.kind === "control") && !clicked) {
        const c = state.control;
        diag.team_control_label = sc.controlLabel(c).slice(0, 80);
        diag.opened_via = state.kind === "preview" ? "view_all" : state.via;
        const href = c.tagName === "A" ? c.getAttribute("href") : null;
        if (href && href !== "#" && !/^javascript:/i.test(href)) {
          // A real destination: never clicked here. The orchestrator navigates (layer 3) after validation.
          const v = validateRelatedListUrl(c.href, scope.approvedOrigin, req.id, cfg.relatedListPathPattern);
          if (!v.ok) return stop("navigation_blocked", ["related_list_link_rejected:" + v.reason]);
          result.navigation = { required: true, next_url: v.url };
          return stop("navigation_required", ["opportunity_team_list_is_on_another_page"]);
        }
        c.click();
        clicked = true;
        waitUntil = Date.now() + timing.tableWaitMs;
      } else if (Date.now() >= waitUntil) {
        if (state.kind === "loading" || clicked) {
          return stop("timeout", [state.kind === "loading" ? "opportunity_team_still_loading" : "opportunity_team_list_not_displayed_in_time"]);
        }
        return stop("control_missing", ["no_opportunity_team_control_found"]);
      }
      await sleep(Math.min(250, timing.settleMs));
    }

    // 3. read the list: scroll for lazy / virtual rows, follow in-page pagination
    let table = state.table;
    let cols = { memberCol: state.memberCol, roleCol: state.roleCol };
    const seen = new Map();
    let limitHit = null;
    let rounds = 0;
    const maxRounds = opts.maxRounds || 400;
    const collect = () => {
      readMemberRows(dom, table, cols, scope.approvedOrigin).forEach((r) => {
        if (!seen.has(r.key)) seen.set(r.key, r);
        if (seen.size > cfg.maxMembers) limitHit = limitHit || "member_limit_reached";
      });
    };
    const waitNotLoading = async () => {
      const until = Date.now() + timing.loadWaitMs;
      while (dom.isLoading() && Date.now() < until) await sleep(Math.min(250, timing.settleMs));
    };
    const relocate = () => {
      const r = sc.teamTables().tables.filter((t) => t.memberCol !== undefined && sc.viewAllIn(t.table).length === 0);
      return r.length === 1 ? r[0] : null;
    };
    const sweepPage = async () => {
      const scroller = findScroller(dom, doc, table);
      scroller.scrollTop = 0;
      await sleep(timing.settleMs);
      let bottomStable = 0;
      while (!limitHit) {
        if (Date.now() > deadline) limitHit = "timeout";
        else if (rounds++ >= maxRounds) limitHit = "round_limit";
        if (limitHit) break;
        const before = seen.size;
        collect();
        if (limitHit) break;
        const atBottom = scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 2;
        if (!atBottom) {
          scroller.scrollTop += Math.max(40, Math.floor(scroller.clientHeight * 0.8));
          await sleep(timing.settleMs);
          collect();
          continue;
        }
        await sleep(timing.settleMs);
        await waitNotLoading();
        collect();
        if (seen.size === before) {
          if (++bottomStable >= 2) break;
        } else bottomStable = 0;
        scroller.scrollTop = scroller.scrollHeight;
      }
      scroller.scrollTop = 0;
    };

    let pagesVisited = 1;
    let followed = false;
    let pg = { present: false, hasNext: false };
    let failure = null;
    try {
      await sweepPage();
      for (;;) {
        pg = sc.paging(sc.containerOf(table), table);
        if (limitHit || !pg.hasNext || !pg.control || opts.followPagination === false) break;
        if (pagesVisited >= scope.maxPages) {
          limitHit = "page_limit_reached";
          break;
        }
        const href = pg.control.getAttribute("href");
        if (pg.control.tagName === "A" && href && href !== "#" && !/^javascript:/i.test(href)) {
          limitHit = "pagination_link_not_followed";
          break;
        }
        const sig = () => dom.bodyRows(table).slice(0, 3).map((tr) => normalizeText(tr.textContent)).join("|");
        const before = sig();
        pg.control.click();
        followed = true;
        const until = Date.now() + timing.loadWaitMs;
        let changed = false;
        while (Date.now() < until) {
          await sleep(Math.min(250, timing.settleMs));
          const again = relocate();
          if (again) {
            table = again.table;
            cols = { memberCol: again.memberCol, roleCol: again.roleCol };
            if (sig() !== before && !dom.isLoading()) {
              changed = true;
              break;
            }
          }
        }
        if (!changed) {
          limitHit = "pagination_stalled";
          break;
        }
        pagesVisited++;
        await sweepPage();
      }
    } catch (e) {
      failure = "exception: " + (e && e.message ? e.message : String(e));
    }

    // 4. decide. The page must still be the expected opportunity.
    const id2 = checkIdentity();
    if (!id2.ok) return stop("identity_mismatch", id2.reasons);
    const connected = table.isConnected;
    if (connected) pg = sc.paging(sc.containerOf(table), table);
    const evidence = connected ? sc.expectedCount(sc.containerOf(table), table) : { text: null, heading: null };
    let expected = evidence.text || evidence.heading;
    const reasons = [];
    if (evidence.text && evidence.heading && !evidence.heading.lowerBound && !evidence.text.lowerBound && evidence.text.count !== evidence.heading.count) {
      reasons.push("count_evidence_conflict");
      expected = null;
    }
    const rows = [...seen.values()];
    diag.members_read = rows.length;
    diag.pages_visited = pagesVisited;
    diag.expected_count = expected;
    diag.rounds = rounds;
    diag.paging_followed = followed;
    diag.elapsed_ms = Date.now() - started;

    const mm = matchMembers(rows, matcher);
    Object.assign(diag, mm.problems);
    const observed = mm.matches.map((m) => m.employee_id);
    if (failure) return stop("parsing_error", [failure], { observed });
    if (limitHit === "timeout") return stop("timeout", ["collection_deadline_reached"], { observed });
    if (mm.problemCount) {
      return stop("parsing_error", Object.entries(mm.problems).filter((e) => e[1]).map((e) => e[0] + ":" + e[1]), { observed });
    }
    const loadingNow = dom.isLoading();
    const emptyMsg = connected && sc.findEmpty();
    if (!rows.length && !limitHit && !loadingNow && !pg.hasNext && (emptyMsg || (expected && !expected.lowerBound && expected.count === 0))) {
      return stop("empty_verified", ["no_members_and_empty_state_or_zero_count"], { matches: [] });
    }
    const verdict = reasons.length
      ? { complete: false, reasons: [] }
      : assessCompleteness({ loading: loadingNow, limitHit, pagination: pg, expected, uniqueRows: rows.length, pagesVisited });
    if (!verdict.complete) return stop("incomplete", reasons.concat(verdict.reasons), { observed });
    return stop("complete_verified", verdict.reasons, { matches: mm.matches });
  }

  // ------------------------------------------------------------------------------------------ layer 3
  // adapter (supplied by the orchestrator; no tab APIs here):
  //   navigate(url) -> Promise      open `url` and resolve when its document can be inspected (may reject)
  //   document()   -> Document      the document now displayed
  //   currentUrl() -> string        the URL now displayed
  // Only a validated opportunity hyperlink and, when the list is on another page, a validated related-list link are
  // ever passed to navigate().
  async function collectOpportunityTeam(request, scopeInput, config, adapter, opts) {
    opts = opts || {};
    const pre = Scope.validateScope(scopeInput);
    const early = (status, reasons) => finish(newResult(canonicalOpportunityId(request && request.opportunity_id)), status, reasons);
    if (!pre.ok) return early("scope_rejected", pre.errors);
    const req = validateRequest(request, pre.scope.approvedOrigin);
    if (!req.ok) return early("request_rejected", [req.reason]);
    if (!adapter || typeof adapter.navigate !== "function" || typeof adapter.document !== "function" || typeof adapter.currentUrl !== "function") {
      return early("configuration_error", ["navigation_adapter_incomplete"]);
    }
    const hop = async (url) => {
      try {
        await adapter.navigate(url);
        return null;
      } catch (e) {
        const timedOut = e && (e.name === "TimeoutError" || e.code === "timeout");
        return early(timedOut ? "timeout" : "navigation_failed", [timedOut ? "navigation_timed_out" : "navigation_failed"]);
      }
    };
    const failed = await hop(req.url);
    if (failed) return failed;
    const maxHops = 2;
    for (let i = 0; i <= maxHops; i++) {
      const res = await extractOpportunityTeamOnPage(request, scopeInput, config, { ...opts, document: adapter.document(), getCurrentUrl: () => adapter.currentUrl() });
      res.diagnostics.navigation_hops = i + 1;
      if (res.status !== "navigation_required") return res;
      if (i === maxHops) return finish(res, "navigation_blocked", ["too_many_navigation_hops"]);
      const bad = await hop(res.navigation.next_url);
      if (bad) return bad;
    }
    return early("navigation_blocked", ["too_many_navigation_hops"]);
  }

  return {
    DEFAULT_CONFIG,
    mergeConfig,
    labelMatches,
    parseHeadingCount,
    identityFromUrl,
    validateRelatedListUrl,
    parseUserLink,
    evaluateIdentity,
    validateRequest,
    matchMembers,
    verificationFor,
    toMembershipRecord,
    extractOpportunityTeamOnPage,
    collectOpportunityTeam,
  };
});
