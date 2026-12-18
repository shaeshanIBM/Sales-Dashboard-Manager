// Opportunity table extraction (Milestone 5.1).
//
// Reads the *visible* Lightning opportunity list from the DOM only. No Salesforce API, no network access, and no
// navigation: record hyperlinks are read and validated, never followed. Requires collection_scope.js to be loaded first
// (classic script: globalThis.SFCollectionScope) or required (node).
//
// Layout of this file:
//   1. pure helpers (text/amount/date parsing, header mapping, record building, completeness assessment, payload
//      conversion) - unit-tested in node without a DOM;
//   2. DOM readers and the async extractor - tested against fictional local HTML fixtures in headless Chrome.
(function (root, factory) {
  const Scope = typeof module !== "undefined" && module.exports ? require("./collection_scope.js") : root.SFCollectionScope;
  const api = factory(Scope);
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SFOppExtract = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function (Scope) {
  // ------------------------------------------------------------------------------------------ pure helpers
  const normalizeText = (s) => String(s == null ? "" : s).replace(/[\u00a0\s]+/g, " ").trim();

  const FIELD_BY_HEADER = {
    "opportunity name": "opportunity_name",
    opportunity: "opportunity_name",
    "account name": "account_name",
    account: "account_name",
    "opportunity legacy id": "legacy_id",
    "legacy id": "legacy_id",
    stage: "stage",
    amount: "amount",
    "opportunity amount": "amount",
    "amount (converted)": "amount_converted",
    "opportunity amount (converted)": "amount_converted",
    currency: "currency",
    "opportunity currency": "currency",
    "currency iso code": "currency",
    "close date": "close_date",
    "opportunity owner": "owner",
    owner: "owner",
    "owner full name": "owner",
    "next step": "next_step",
    "probability (%)": "probability",
    probability: "probability",
  };

  function normalizeHeader(label) {
    return normalizeText(label)
      .replace(/^sort(ed)? by:?\s*/i, "")
      .replace(/:?\s*(ascending|descending|sorted).*$/i, "")
      .replace(/\*+$/, "")
      .trim()
      .toLowerCase();
  }

  // labels: header strings aligned with the row cells. Returns the first column index per known field.
  function mapHeaders(labels) {
    const columns = {};
    const duplicates = [];
    labels.forEach((label, i) => {
      const field = FIELD_BY_HEADER[normalizeHeader(label)];
      if (!field) return;
      if (columns[field] === undefined) columns[field] = i;
      else duplicates.push(field);
    });
    return { columns, duplicates };
  }

  const CURRENCY_CODES = new Set(["CAD", "USD", "EUR", "GBP", "AUD", "NZD", "JPY", "CNY", "CHF", "INR", "MXN", "BRL", "SEK", "NOK", "DKK", "SGD", "HKD", "ZAR"]);

  function parseNumberToken(tok) {
    const lastDot = tok.lastIndexOf(".");
    const lastComma = tok.lastIndexOf(",");
    let s = tok;
    if (lastDot >= 0 && lastComma >= 0) {
      const dec = lastDot > lastComma ? "." : ",";
      const grp = dec === "." ? "," : ".";
      s = tok.split(grp).join("").replace(dec, ".");
    } else if (lastComma >= 0) {
      s = /^\d{1,3}(,\d{3})+$/.test(tok) ? tok.replace(/,/g, "") : tok.replace(",", ".");
    } else if (lastDot >= 0 && (tok.match(/\./g) || []).length > 1) {
      s = /^\d{1,3}(\.\d{3})+$/.test(tok) ? tok.replace(/\./g, "") : "x";
    }
    const n = Number(s);
    return Number.isFinite(n) ? n : null;
  }

  // Displayed money -> { amount, currency, issue }. A bare "$" or "¥" never implies a currency.
  function parseAmount(text) {
    const t = normalizeText(text);
    const out = { amount: null, currency: null, issue: null };
    if (!t) return out;
    if (/CA\$|\bC\$/.test(t)) out.currency = "CAD";
    else if (/US\$/.test(t)) out.currency = "USD";
    else if (/\bAU\$|\bA\$/.test(t)) out.currency = "AUD";
    else if (t.indexOf("€") >= 0) out.currency = "EUR";
    else if (t.indexOf("£") >= 0) out.currency = "GBP";
    else if (t.indexOf("₹") >= 0) out.currency = "INR";
    const code = (t.match(/\b[A-Z]{3}\b/g) || []).find((c) => CURRENCY_CODES.has(c));
    if (code) out.currency = code;
    if (/\d\s*[kKmMbB]\b/.test(t)) {
      out.issue = "abbreviated_amount";
      return out;
    }
    const m = t.match(/\d[\d.,]*/);
    if (!m) {
      out.issue = "no_number";
      return out;
    }
    const n = parseNumberToken(m[0].replace(/[.,]+$/, ""));
    if (n === null) {
      out.issue = "unparseable_number";
      return out;
    }
    const negative = /-\s*[^\d-]*$/.test(t.slice(0, t.indexOf(m[0]))) || /^\(.*\)$/.test(t);
    out.amount = negative ? -n : n;
    return out;
  }

  const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };
  const monthOf = (name) => MONTHS[name.slice(0, 3).toLowerCase()];
  function validYmd(y, m, d) {
    const dt = new Date(Date.UTC(y, m - 1, d));
    return dt.getUTCFullYear() === y && dt.getUTCMonth() === m - 1 && dt.getUTCDate() === d;
  }
  const isoDate = (y, m, d) => (validYmd(y, m, d) ? `${String(y).padStart(4, "0")}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}` : null);

  // Displayed date -> { iso, ambiguous }. Purely numeric dates such as 3/4/2027 are NOT guessed.
  function parseDisplayedDate(text) {
    const t = normalizeText(text);
    const out = { iso: null, ambiguous: false };
    if (!t) return out;
    let m = t.match(/^(\d{4})-(\d{2})-(\d{2})(?:$|[T\s])/);
    if (m) {
      out.iso = isoDate(+m[1], +m[2], +m[3]);
      return out;
    }
    m = t.match(/^(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$/);
    if (m && monthOf(m[2])) {
      out.iso = isoDate(+m[3], monthOf(m[2]), +m[1]);
      return out;
    }
    m = t.match(/^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$/);
    if (m && monthOf(m[1])) {
      out.iso = isoDate(+m[3], monthOf(m[1]), +m[2]);
      return out;
    }
    m = t.match(/^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/);
    if (m) {
      const a = +m[1];
      const b = +m[2];
      const y = +m[3];
      if (a === b) out.iso = isoDate(y, a, b);
      else if (a > 12 && b <= 12) out.iso = isoDate(y, b, a);
      else if (b > 12 && a <= 12) out.iso = isoDate(y, a, b);
      else out.ambiguous = true;
    }
    return out;
  }

  function parseProbability(text) {
    const m = normalizeText(text).match(/^(\d{1,3}(?:\.\d+)?)\s*%?$/);
    if (!m) return null;
    const n = Number(m[1]);
    return n >= 0 && n <= 100 ? n : null;
  }

  // "125 items", "50+ items", "Showing 26-50 of 125" -> { count, lowerBound } | null.  "Page 2 of 5" is not an item count.
  function parseExpectedCount(text) {
    const t = normalizeText(text);
    const num = (s) => Number(s.replace(/,/g, ""));
    let m = t.match(/\d[\d,]*\s*(?:-|–|to)\s*\d[\d,]*\s+of\s+(\d[\d,]*)(\+)?/i);
    if (m) return { count: num(m[1]), lowerBound: !!m[2] };
    m = t.match(/(\d[\d,]*)(\+)?\s+(?:items?|results?|records?)\b/i);
    if (m) return { count: num(m[1]), lowerBound: !!m[2] };
    return null;
  }

  function parsePageInfo(text) {
    const m = normalizeText(text).match(/\bpage\s+(\d+)\s+of\s+(\d+)\b/i);
    return m ? { current: Number(m[1]), total: Number(m[2]) } : null;
  }

  function matchesListName(label, expected) {
    const want = normalizeText(expected).toLowerCase();
    const have = normalizeText(label).toLowerCase();
    if (!want || !have) return false;
    return have === want || have.split(/[|•·\u2013\u2014]/).some((tok) => tok.trim() === want);
  }

  // obs: { cells: [{ text, label, truncated, links: [{ href, recordId }] }] } -> record (never throws, never invents values).
  function buildRecord(obs, ctx) {
    const warnings = [];
    const rejected = [];
    let misaligned = false;
    const cellFor = (field) => {
      const byLabel = obs.cells.find((c) => c.label && FIELD_BY_HEADER[normalizeHeader(c.label)] === field);
      if (byLabel) return byLabel;
      if (ctx.columns[field] === undefined) return null;
      if (obs.cells.length !== ctx.headerCount) {
        misaligned = true;
        return null;
      }
      return obs.cells[ctx.columns[field]] || null;
    };
    const textOf = (field) => {
      const c = cellFor(field);
      if (!c) return null;
      const v = normalizeText(c.text);
      if (v && c.truncated) warnings.push("truncated_" + field);
      return v || null;
    };

    const resolveLink = (field, type, label) => {
      const cell = cellFor(field);
      if (!cell) return null;
      if (!cell.links.length) {
        warnings.push("missing_" + label + "_link");
        return null;
      }
      const ok = new Map();
      cell.links.forEach((l) => {
        const r = Scope.parseRecordUrl(l.href, ctx.approvedOrigin, type);
        if (!r.ok) {
          rejected.push({ field: label, reason: r.reason });
          return;
        }
        if (l.recordId) {
          const attr = Scope.checkSalesforceId(l.recordId);
          if (!attr.id || attr.id !== r.id) {
            rejected.push({ field: label, reason: "record_id_attribute_mismatch" });
            return;
          }
        }
        ok.set(r.id, r);
      });
      if (ok.size === 0) {
        warnings.push("rejected_" + label + "_link");
        return null;
      }
      if (ok.size > 1) {
        warnings.push("ambiguous_" + label + "_links");
        return null;
      }
      return [...ok.values()][0];
    };

    const opp = resolveLink("opportunity_name", "Opportunity", "opportunity");
    const acct = resolveLink("account_name", "Account", "account");

    // Money: nothing is assumed. Currency comes from the cell text or an explicit currency column only.
    const amtCell = cellFor("amount");
    const convCell = cellFor("amount_converted");
    const curCell = cellFor("currency");
    const orig = amtCell ? parseAmount(amtCell.text) : { amount: null, currency: null, issue: null };
    if (orig.issue) warnings.push("amount_" + orig.issue);
    const curCol = curCell && /^[A-Za-z]{3}$/.test(normalizeText(curCell.text)) ? normalizeText(curCell.text).toUpperCase() : null;
    const originalCurrency = orig.currency || curCol || null;
    if (orig.currency && curCol && orig.currency !== curCol) warnings.push("currency_conflict");
    if (orig.amount !== null && !originalCurrency) warnings.push("currency_unknown");
    const conv = convCell ? parseAmount(convCell.text) : null;
    let cad = null;
    if (conv && conv.issue) warnings.push("converted_" + conv.issue);
    if (conv && conv.amount !== null) {
      if (conv.currency === "CAD") cad = conv.amount;
      else warnings.push("converted_currency_not_cad");
    }
    if (originalCurrency === "CAD" && orig.amount !== null) {
      if (cad !== null && Math.abs(cad - orig.amount) > 0.005) warnings.push("cad_conflict");
      cad = orig.amount;
    }

    const dateCell = cellFor("close_date");
    const dateText = dateCell ? normalizeText(dateCell.text) : "";
    const date = dateText ? parseDisplayedDate(dateText) : { iso: null, ambiguous: false };
    if (dateText && !date.iso) warnings.push(date.ambiguous ? "close_date_ambiguous" : "close_date_unparseable");

    const probCell = cellFor("probability");
    const probText = probCell ? normalizeText(probCell.text) : "";
    const probability = probText ? parseProbability(probText) : null;
    if (probText && probability === null) warnings.push("probability_unparseable");

    const legacy = textOf("legacy_id");
    if (legacy && opp) {
      const l = Scope.checkSalesforceId(legacy);
      // Informational only: the legacy id is never used as the record id.
      if (l.id && l.id !== opp.id) warnings.push("legacy_id_differs_from_record_id");
    }
    if (misaligned) warnings.push("column_misalignment");
    if (!opp) warnings.push("no_opportunity_id");

    return {
      opportunity_id: opp ? opp.id : null,
      opportunity_url: opp ? opp.url : null,
      legacy_id: legacy,
      name: textOf("opportunity_name"),
      account_id: acct ? acct.id : null,
      account_name: textOf("account_name"),
      account_url: acct ? acct.url : null,
      stage: textOf("stage"),
      original_amount: orig.amount,
      original_currency: originalCurrency,
      cad_amount: cad,
      close_date: date.iso,
      owner: textOf("owner"),
      next_step: textOf("next_step"),
      probability,
      display: { amount: amtCell ? normalizeText(amtCell.text) : null, converted: convCell ? normalizeText(convCell.text) : null, close_date: dateText || null },
      warnings: [...new Set(warnings)],
      rejected_links: rejected,
    };
  }

  const COMPARED_FIELDS = ["name", "account_id", "stage", "original_amount", "original_currency", "cad_amount", "close_date", "owner"];

  // Accumulates unique rows. Re-reading the same row (virtual scrolling) is a benign duplicate; a re-read that
  // differs in a compared field is recorded as a conflict (the first observation is kept).
  function createCollector(maxRows) {
    const map = new Map();
    const stats = { observations: 0, duplicates: 0, conflicts: [], capped: false };
    return {
      stats,
      get size() {
        return map.size;
      },
      records: () => [...map.values()],
      add(record, textKey) {
        stats.observations++;
        const key = record.opportunity_id ? "id:" + record.opportunity_id : "txt:" + textKey;
        const prev = map.get(key);
        if (prev) {
          stats.duplicates++;
          const fields = COMPARED_FIELDS.filter((f) => prev[f] !== record[f]);
          if (fields.length && record.opportunity_id) stats.conflicts.push({ opportunity_id: record.opportunity_id, fields });
          return false;
        }
        if (map.size >= maxRows) {
          stats.capped = true;
          return false;
        }
        map.set(key, record);
        return true;
      },
    };
  }

  // Never reports "complete" just because no new rows appeared. Completeness needs positive evidence:
  // an exact displayed item count equal to the unique rows read, or the last page of a followed pagination.
  function assessCompleteness(inp) {
    const reasons = [];
    const done = (status, complete) => ({ status, complete, reasons });
    if (inp.loading) {
      reasons.push("still_loading");
      return done("unverified", false);
    }
    if (inp.limitHit) {
      reasons.push(inp.limitHit);
      return done("partial", false);
    }
    const pg = inp.pagination || { present: false, hasNext: false };
    if (pg.hasNext) {
      reasons.push(pg.nextControlMissing ? "next_control_not_found" : "more_pages_available");
      return done("partial", false);
    }
    const exp = inp.expected;
    if (exp) {
      if (exp.lowerBound) {
        reasons.push("count_is_lower_bound");
        return done("partial", false);
      }
      if (inp.uniqueRows < exp.count) {
        reasons.push("fewer_rows_than_expected");
        return done("partial", false);
      }
      if (inp.uniqueRows > exp.count) {
        reasons.push("more_rows_than_expected");
        return done("unverified", false);
      }
      reasons.push("count_matches_displayed_total");
      return done("complete_verified", true);
    }
    if (pg.present) {
      reasons.push("last_page_reached");
      return done("complete_verified", true);
    }
    reasons.push("no_completeness_evidence");
    return done("unverified", false);
  }

  // Unique accounts keyed by account record id (never by display name).
  function groupAccounts(records) {
    const map = new Map();
    let withoutId = 0;
    records.forEach((r) => {
      if (!r.account_id) {
        withoutId++;
        return;
      }
      let a = map.get(r.account_id);
      if (!a) {
        a = { account_id: r.account_id, account_url: r.account_url, account_names: [], opportunity_ids: [] };
        map.set(r.account_id, a);
      }
      if (r.account_name && a.account_names.indexOf(r.account_name) < 0) a.account_names.push(r.account_name);
      if (r.opportunity_id) a.opportunity_ids.push(r.opportunity_id);
    });
    return { accounts: [...map.values()], rowsWithoutAccountId: withoutId };
  }

  // v3-payload shape understood by dashboard/config.parse_payload (M5.1R). Rows without a verified Salesforce opportunity
  // record id are NOT sent (the dashboard identifies opportunities strictly by record id). Membership is authoritative
  // only from each opportunity's own Opportunity Team. This table extractor never reads it; `memberships` (optional) are
  // the records built by SFOppTeamExtract.toMembershipRecord (M5.2R). An opportunity without a record stays UNVERIFIED in
  // the dashboard (never inferred from the owner, the account or the list the row was found in). Records for
  // opportunities that are not being sent are dropped.
  function toPayload(extraction, memberships) {
    const sendable = extraction.rows.filter((r) => r.opportunity_id);
    const skipped = extraction.rows.length - sendable.length;
    const complete = extraction.complete && skipped === 0;
    const diag = extraction.diagnostics || { duplicates: 0, conflicts: [] };
    const sendIds = new Set(sendable.map((r) => r.opportunity_id));
    const records = (memberships || []).filter((m) => m && sendIds.has(m.opportunity_id));
    return {
      schema_version: "3.0",
      opportunities: sendable.map((r) => ({
        opportunity_id: r.opportunity_id,
        name: r.name,
        account_id: r.account_id || "",
        account_name: r.account_name,
        owner: r.owner,
        stage: r.stage,
        original_amount: r.original_amount,
        original_currency: r.original_currency || "",
        cad_amount: r.cad_amount,
        close_date: r.close_date,
        next_step: r.next_step,
        legacy_id: r.legacy_id,
        probability: r.probability,
        collection_periods: r.collection_periods || [],
        opportunity_url: r.opportunity_url,
        account_url: r.account_url,
        extraction_warnings: r.warnings,
      })),
      products: [],
      opportunity_memberships: records,
      metadata: {
        collection_scope: extraction.scope ? extraction.scope.listName : "unknown",
        completion_status: complete ? "completed" : "partial",
        diagnostics: {
          extraction_status: extraction.status,
          reasons: extraction.reasons,
          rows_read: extraction.rows.length,
          rows_sent: sendable.length,
          rows_without_record_id: skipped,
          membership_records_sent: records.length,
          membership_records_dropped: (memberships || []).length - records.length,
          expected_count: extraction.expected_count,
          duplicates_dropped: diag.duplicates,
          conflicts: diag.conflicts,
        },
      },
    };
  }

  // ------------------------------------------------------------------------------------------ DOM layer
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const HEADING_SEL = "h1, h2, h3, [role='heading'], .slds-page-header__title, .selectedListView";
  const EMPTY_RE = /\b(no items to display|no records to display|no records found|no results found|no opportunities to display)\b/i;
  const NEXT_RE = /^(next( page)?|›|»|>)$/i;

  function makeDom(doc) {
    const win = doc.defaultView;

    const visibleText = (el) => {
      let out = "";
      const walk = (n) => {
        if (n.nodeType === 3) out += n.nodeValue;
        else if (n.nodeType === 1) {
          if (n.tagName === "SCRIPT" || n.tagName === "STYLE") return;
          if (n.classList.contains("slds-assistive-text") || n.getAttribute("aria-hidden") === "true") return;
          n.childNodes.forEach(walk);
        }
      };
      walk(el);
      return normalizeText(out);
    };

    const isVisible = (el) => {
      if (!el || !el.isConnected) return false;
      if (el.closest('[aria-hidden="true"], [hidden]')) return false;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0 || r.right <= 0) return false;
      return typeof el.checkVisibility === "function"
        ? el.checkVisibility({ visibilityProperty: true, checkVisibilityCSS: true })
        : el.offsetParent !== null;
    };

    const isLoading = () =>
      [...doc.querySelectorAll('[aria-busy="true"], .slds-spinner, .slds-spinner_container, [role="progressbar"], [data-loading="true"]')].some(isVisible) ||
      [...doc.querySelectorAll("div, span, p")].some((e) => e.children.length === 0 && /^loading\b/i.test(normalizeText(e.textContent)) && isVisible(e));

    const headerLabels = (table) => {
      const rows = table.querySelectorAll("thead tr");
      let cells = rows.length ? [...rows[rows.length - 1].querySelectorAll("th, td")] : [];
      if (!cells.length) {
        const first = table.querySelector("tr");
        if (first && first.querySelector("th")) cells = [...first.querySelectorAll("th, td")];
      }
      return cells.map((th, i) => {
        const inner = th.querySelector("[title]");
        const label = th.getAttribute("aria-label") || th.getAttribute("title") || (inner && inner.getAttribute("title")) || visibleText(th);
        return normalizeText(label) || "col_" + i;
      });
    };

    const bodyRows = (table) => {
      const trs = table.tBodies.length ? [...table.tBodies].flatMap((b) => [...b.rows]) : [...table.rows].filter((r) => !r.closest("thead"));
      return trs.filter((tr) => !tr.closest('[aria-hidden="true"], [hidden]') && tr.getClientRects().length > 0);
    };

    const readCell = (td) => {
      let text = visibleText(td);
      let truncated = false;
      if (/(…|\.\.\.)$/.test(text)) {
        const holder = td.hasAttribute("title") ? td : td.querySelector("[title]");
        const full = holder ? holder.getAttribute("title") : "";
        const stem = text.replace(/(…|\.\.\.)$/, "");
        if (full && full.length > stem.length && full.indexOf(stem) === 0) text = normalizeText(full);
        else truncated = true;
      }
      return {
        text,
        label: td.getAttribute("data-label") || "",
        truncated,
        links: [...td.querySelectorAll("a[href]")].map((a) => ({ href: a.href, recordId: a.getAttribute("data-recordid") || "" })),
      };
    };

    const readObservation = (tr) => ({ cells: [...tr.children].filter((c) => c.tagName === "TD" || c.tagName === "TH").map(readCell) });
    // Virtual-scroll spacer rows carry neither text nor links.
    const isDataObservation = (obs) => obs.cells.some((c) => c.text || c.links.length);

    const ownLabels = (table) => {
      const labels = [];
      const add = (v) => {
        const t = normalizeText(v);
        if (t) labels.push(t);
      };
      add(table.getAttribute("aria-label"));
      (table.getAttribute("aria-labelledby") || "").split(/\s+/).forEach((id) => {
        const e = id && doc.getElementById(id);
        if (e) add(visibleText(e));
      });
      const cap = table.querySelector("caption");
      if (cap) add(visibleText(cap));
      let a = table.parentElement;
      for (let i = 0; a && i < 12; i++, a = a.parentElement) {
        add(a.getAttribute("aria-label"));
        // Headings are attributed to this table only while no other visible table shares the ancestor.
        if ([...a.querySelectorAll("table")].filter(isVisible).length === 1) {
          [...a.querySelectorAll(HEADING_SEL)].filter((h) => !table.contains(h) && isVisible(h)).forEach((h) => add(visibleText(h)));
        }
      }
      return labels;
    };

    const nearbyTexts = (table) => {
      const texts = new Set();
      let a = table.parentElement;
      for (let i = 0; a && i < 8; i++, a = a.parentElement) {
        [...a.querySelectorAll("*")].slice(0, 2000).forEach((e) => {
          if (table.contains(e) || e.children.length > 4) return;
          const t = visibleText(e);
          if (t && t.length <= 160 && isVisible(e)) texts.add(t);
        });
      }
      return [...texts];
    };

    const nearbyControls = (table) => {
      const out = new Set();
      let a = table.parentElement;
      for (let i = 0; a && i < 8; i++, a = a.parentElement) {
        [...a.querySelectorAll("button, a")].filter((c) => !table.contains(c) && isVisible(c)).forEach((c) => out.add(c));
      }
      return [...out];
    };

    return { win, visibleText, isVisible, isLoading, headerLabels, bodyRows, readObservation, isDataObservation, ownLabels, nearbyTexts, nearbyControls };
  }

  function findScroller(dom, doc, table) {
    let el = table.parentElement;
    while (el && el !== doc.body && el !== doc.documentElement) {
      const oy = dom.win.getComputedStyle(el).overflowY;
      if ((oy === "auto" || oy === "scroll") && el.scrollHeight > el.clientHeight + 1) return el;
      el = el.parentElement;
    }
    return doc.scrollingElement || doc.documentElement;
  }

  function readPagination(dom, table) {
    const info = dom.nearbyTexts(table).map(parsePageInfo).find(Boolean) || null;
    const control = dom.nearbyControls(table).find((c) => NEXT_RE.test(normalizeText(c.getAttribute("aria-label") || c.getAttribute("title") || c.textContent)));
    const disabled = (c) => c.disabled || c.getAttribute("aria-disabled") === "true" || c.classList.contains("slds-is-disabled");
    let hasNext = false;
    let nextControlMissing = false;
    if (control) hasNext = !disabled(control);
    else if (info && info.current < info.total) {
      hasNext = true;
      nextControlMissing = true;
    }
    return { present: !!control || !!info, hasNext, nextControlMissing, control: control && hasNext ? control : null, info };
  }

  function readExpected(dom, table) {
    for (const t of dom.nearbyTexts(table)) {
      if (parsePageInfo(t)) continue;
      const e = parseExpectedCount(t);
      if (e) return e;
    }
    return null;
  }

  // Finds the opportunity list among the *visible* tables. Hidden, previously visited Lightning tables are ignored.
  function locateTable(dom, doc, scope) {
    const all = [...doc.querySelectorAll("table")];
    const visible = all.filter(dom.isVisible);
    const info = { hiddenTablesIgnored: all.length - visible.length, visibleTables: visible.length };
    const shaped = [];
    visible.forEach((table) => {
      const labels = dom.headerLabels(table);
      const map = mapHeaders(labels);
      if (map.columns.opportunity_name === undefined || map.columns.account_name === undefined) return;
      shaped.push({ table, labels, map, ctx: { columns: map.columns, headerCount: labels.length, approvedOrigin: scope.approvedOrigin } });
    });
    if (!shaped.length) return { kind: "none", ...info };

    // A table with data rows must expose at least one verified opportunity record link in its name column.
    const verified = shaped.filter((c) => {
      const sample = dom.bodyRows(c.table).map(dom.readObservation).filter(dom.isDataObservation).slice(0, 5);
      return !sample.length || sample.some((o) => buildRecord(o, c.ctx).opportunity_id);
    });
    if (!verified.length) return { kind: "no_verified_links", ...info };

    const named = verified.filter((c) => dom.ownLabels(c.table).some((l) => matchesListName(l, scope.listName)));
    if (!named.length) {
      return { kind: "list_name_mismatch", ...info, seenLabels: [...new Set(verified.flatMap((c) => dom.ownLabels(c.table)))].slice(0, 6) };
    }
    if (named.length > 1) return { kind: "ambiguous", ...info, candidates: named.length };
    return { kind: "ok", ...info, table: named[0].table, labels: named[0].labels, map: named[0].map, ctx: named[0].ctx };
  }

  const FAILURE_STATUS = { none: "no_table", no_verified_links: "no_table", list_name_mismatch: "list_name_mismatch", ambiguous: "ambiguous_table" };

  // scopeInput: see SFCollectionScope.validateScope. opts (tests only): document, pageOrigin, timing, maxRounds, followPagination.
  async function extractOpportunityTable(scopeInput, opts) {
    opts = opts || {};
    const timing = Object.assign({ settleMs: 700, loadWaitMs: 15000, tableWaitMs: 15000 }, opts.timing || {});
    const base = { schema: "opportunity-extract/1", status: "scope_rejected", complete: false, reasons: [], rows: [], accounts: [], scope: null, expected_count: null, pages: null, table: null, diagnostics: null };
    // Preflight first: nothing touches the page unless the scope is explicit, bounded and confirmed.
    const pre = Scope.validateScope(scopeInput);
    if (!pre.ok) return { ...base, reasons: pre.errors };
    const scope = pre.scope;
    const pageOrigin = opts.pageOrigin || (opts.document || document).defaultView.location.origin;
    if (pageOrigin !== scope.approvedOrigin) return { ...base, scope, status: "wrong_page_origin", reasons: ["page_origin_is_not_the_approved_origin"] };
    const doc = opts.document || document;

    const dom = makeDom(doc);
    const started = Date.now();
    const deadline = started + scope.maxMinutes * 60000;
    const collector = createCollector(scope.maxOpportunities);
    const rejectedLinks = [];
    const maxRounds = opts.maxRounds || scope.maxOpportunities * 2 + 20;
    let limitHit = null;
    let rounds = 0;

    // 1. Wait for the list (delayed rendering). Hidden tables never qualify.
    let loc;
    const tableDeadline = Date.now() + timing.tableWaitMs;
    for (;;) {
      loc = locateTable(dom, doc, scope);
      if (loc.kind === "ok" && dom.isLoading() && dom.bodyRows(loc.table).length === 0) loc = { ...loc, kind: "loading" };
      if (loc.kind === "ok" || Date.now() >= tableDeadline) break;
      await sleep(Math.min(250, timing.settleMs));
    }
    const emptyShown = () => [...doc.querySelectorAll("div, span, p")].some((e) => e.children.length === 0 && EMPTY_RE.test(normalizeText(e.textContent)) && dom.isVisible(e));
    if (loc.kind !== "ok") {
      const headingMatches = [...doc.querySelectorAll(HEADING_SEL)].some((h) => dom.isVisible(h) && matchesListName(dom.visibleText(h), scope.listName));
      if (emptyShown() && headingMatches && !dom.isLoading()) {
        return { ...base, scope, status: "empty_verified", complete: true, reasons: ["empty_message_under_matching_list_heading"], table: { list_name: scope.listName } };
      }
      return {
        ...base,
        scope,
        status: loc.kind === "loading" ? "timeout" : FAILURE_STATUS[loc.kind] || "no_table",
        reasons: [loc.kind],
        table: { hidden_tables_ignored: loc.hiddenTablesIgnored, visible_tables: loc.visibleTables, seen_labels: loc.seenLabels || [], candidates: loc.candidates || 0 },
      };
    }

    let table = loc.table;
    let ctx = loc.ctx;
    const collect = () => {
      dom.bodyRows(table).forEach((tr) => {
        const obs = dom.readObservation(tr);
        if (!dom.isDataObservation(obs)) return;
        const rec = buildRecord(obs, ctx);
        // Rejected links are logged once per unique row, not once per re-observation.
        if (collector.add(rec, obs.cells.map((c) => c.text).join("\u0001"))) rec.rejected_links.forEach((r) => rejectedLinks.push(r));
        if (collector.stats.capped) limitHit = limitHit || "scope_limit_reached";
      });
    };
    const waitNotLoading = async () => {
      const until = Date.now() + timing.loadWaitMs;
      while (dom.isLoading() && Date.now() < until) await sleep(Math.min(250, timing.settleMs));
    };
    // Steps through the scroll range (virtual scrolling renders only a window) and re-checks the bottom
    // several times (lazy loading appends rows only after the bottom is reached).
    const sweepPage = async () => {
      const scroller = findScroller(dom, doc, table);
      scroller.scrollTop = 0;
      await sleep(timing.settleMs);
      let bottomStable = 0;
      while (!limitHit) {
        if (Date.now() > deadline) limitHit = "timeout";
        else if (rounds++ >= maxRounds) limitHit = "round_limit";
        if (limitHit) break;
        const before = collector.size;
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
        if (collector.size === before) {
          if (++bottomStable >= 2) break;
        } else bottomStable = 0;
        scroller.scrollTop = scroller.scrollHeight;
      }
      scroller.scrollTop = 0;
    };

    let pagesVisited = 1;
    let followedPagination = false;
    let pg = { present: false, hasNext: false };
    let failure = null;
    try {
      await sweepPage();
      for (;;) {
        pg = readPagination(dom, table);
        if (limitHit || !pg.hasNext || !pg.control || opts.followPagination === false) break;
        if (pagesVisited >= scope.maxPages) {
          limitHit = "page_limit_reached";
          break;
        }
        // Only in-page controls are clicked; an anchor with a real destination is never followed.
        const href = pg.control.getAttribute("href");
        if (pg.control.tagName === "A" && href && href !== "#" && !/^javascript:/i.test(href)) {
          limitHit = "pagination_link_not_followed";
          break;
        }
        const sig = () => dom.bodyRows(table).slice(0, 3).map((tr) => normalizeText(tr.textContent)).join("|");
        const before = sig();
        pg.control.click();
        followedPagination = true;
        const until = Date.now() + timing.loadWaitMs;
        let changed = false;
        while (Date.now() < until) {
          await sleep(Math.min(250, timing.settleMs));
          const again = locateTable(dom, doc, scope);
          if (again.kind === "ok") {
            table = again.table;
            ctx = again.ctx;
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

    // Final read of the list's own status text (a "50+ items" label may have become exact after loading).
    const connected = table.isConnected;
    if (connected) pg = readPagination(dom, table);
    const expected = connected ? readExpected(dom, table) : null;
    const rows = collector.records();
    const loadingNow = dom.isLoading();
    let verdict;
    if (failure) verdict = { status: "partial", complete: false, reasons: [failure] };
    else if (!rows.length && !limitHit && !loadingNow && !pg.hasNext && emptyShown()) {
      verdict = { status: "empty_verified", complete: true, reasons: ["empty_message_with_matching_table"] };
    } else {
      verdict = assessCompleteness({ loading: loadingNow, limitHit, pagination: pg, expected, uniqueRows: rows.length, pagesVisited });
    }
    const grouped = groupAccounts(rows);
    const reasons = verdict.reasons.slice();
    const accountsWithinScope = grouped.accounts.length <= scope.maxAccounts;
    if (!accountsWithinScope) reasons.push("account_limit_exceeded");
    const unresolved = rows.filter((r) => !r.opportunity_id).length;
    if (unresolved) reasons.push("rows_without_record_id");

    return {
      schema: "opportunity-extract/1",
      status: verdict.status,
      complete: verdict.complete,
      reasons,
      scope,
      rows,
      accounts: grouped.accounts,
      expected_count: expected,
      pages: { visited: pagesVisited, has_next: !!pg.hasNext, followed: followedPagination },
      table: {
        list_name: scope.listName,
        headers: loc.labels,
        column_map: loc.map.columns,
        duplicate_columns: loc.map.duplicates,
        hidden_tables_ignored: loc.hiddenTablesIgnored,
      },
      diagnostics: {
        observations: collector.stats.observations,
        duplicates: collector.stats.duplicates,
        conflicts: collector.stats.conflicts,
        rejected_links: rejectedLinks.slice(0, 50),
        rows_without_account_id: grouped.rowsWithoutAccountId,
        accounts_within_scope: accountsWithinScope,
        unresolved_rows: unresolved,
        rounds,
        elapsed_ms: Date.now() - started,
      },
    };
  }

  return {
    normalizeText,
    normalizeHeader,
    mapHeaders,
    parseAmount,
    parseDisplayedDate,
    parseProbability,
    parseExpectedCount,
    parsePageInfo,
    matchesListName,
    buildRecord,
    createCollector,
    assessCompleteness,
    groupAccounts,
    toPayload,
    extractOpportunityTable,
    // DOM helpers re-used by extension/opportunity_team_extract.js (M5.2R)
    makeDom,
    findScroller,
    readPagination,
    sleep,
    HEADING_SEL,
  };
});
