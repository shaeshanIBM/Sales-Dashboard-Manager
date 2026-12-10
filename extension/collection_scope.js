// Collection-scope preflight and navigation guard (no DOM access, no network access).
// Loaded as a classic script (globalThis.SFCollectionScope) and as a CommonJS module for tests.
//
// Design rule: nothing collects data unless the caller supplies an explicit, bounded scope that the
// user has confirmed. There is no "collect everything" default and no organisation-wide mode.
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SFCollectionScope = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  // Hard ceilings: a scope may be tighter than these but never looser.
  const LIMITS = Object.freeze({ MAX_OPPORTUNITIES: 1000, MAX_ACCOUNTS: 500, MAX_PAGES: 40, MAX_MINUTES: 30 });
  const ID_PREFIX = Object.freeze({ Opportunity: "006", Account: "001" });
  const B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345";

  // Mirrors the host permissions in manifest.json (*.salesforce.com, *.force.com), https only, no port.
  function isApprovedOrigin(origin) {
    let u;
    try {
      u = new URL(origin);
    } catch (e) {
      return false;
    }
    if (u.protocol !== "https:" || u.username || u.password || u.port) return false;
    if (u.pathname !== "/" || u.search || u.hash) return false;
    return /^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*\.(force|salesforce)\.com$/.test(u.hostname);
  }

  // Salesforce 15-character IDs are case sensitive; the 18-character form appends a 3-character case checksum.
  function idSuffix(id15) {
    let out = "";
    for (let chunk = 0; chunk < 3; chunk++) {
      let bits = 0;
      for (let i = 0; i < 5; i++) {
        const c = id15.charAt(chunk * 5 + i);
        if (c >= "A" && c <= "Z") bits += 1 << i;
      }
      out += B32.charAt(bits);
    }
    return out;
  }

  // Returns { id: <canonical 18-char id> | null, reason }.
  function checkSalesforceId(raw) {
    const s = typeof raw === "string" ? raw.trim() : "";
    if (!/^[A-Za-z0-9]+$/.test(s) || (s.length !== 15 && s.length !== 18)) return { id: null, reason: "malformed_id" };
    if (s.length === 15) return { id: s + idSuffix(s), reason: null };
    if (idSuffix(s.slice(0, 15)) !== s.slice(15)) return { id: null, reason: "id_checksum_mismatch" };
    return { id: s, reason: null };
  }

  // Validates a Lightning record URL (already absolute, e.g. HTMLAnchorElement.href) against the approved origin.
  // Only /lightning/r/{Opportunity|Account}/{id}/view is recognised; anything else is rejected, never navigated to.
  function parseRecordUrl(href, approvedOrigin, expectedType) {
    const rej = (reason) => ({ ok: false, reason });
    if (typeof href !== "string" || !href) return rej("empty_href");
    if (!isApprovedOrigin(approvedOrigin)) return rej("approved_origin_invalid");
    let u;
    try {
      u = new URL(href);
    } catch (e) {
      return rej("unparseable_url");
    }
    if (u.protocol !== "https:") return rej("scheme_not_allowed");
    if (u.username || u.password) return rej("credentials_in_url");
    if (u.origin !== approvedOrigin) return rej("origin_not_approved");
    const m = u.pathname.match(/^\/lightning\/r\/(Opportunity|Account)\/([A-Za-z0-9]{15}|[A-Za-z0-9]{18})\/view\/?$/);
    if (!m) return rej("path_not_a_record_view");
    if (expectedType && m[1] !== expectedType) return rej("record_type_mismatch");
    const c = checkSalesforceId(m[2]);
    if (!c.id) return rej(c.reason);
    if (c.id.indexOf(ID_PREFIX[m[1]]) !== 0) return rej("id_prefix_mismatch");
    return { ok: true, type: m[1], id: c.id, url: u.origin + u.pathname.replace(/\/$/, "") };
  }

  // Throws unless a later collection stage may open `href`. Used before any tab navigation.
  function assertNavigable(href, approvedOrigin, expectedType) {
    const r = parseRecordUrl(href, approvedOrigin, expectedType);
    if (!r.ok) throw new Error("Navigation blocked: " + r.reason);
    return r.url;
  }

  const isBoundedInt = (v, max) => Number.isInteger(v) && v >= 1 && v <= max;

  // Preflight: returns { ok, errors, scope } where scope is a frozen, normalised copy only when ok.
  function validateScope(input) {
    const errors = [];
    const s = input && typeof input === "object" ? input : {};
    if (!isApprovedOrigin(s.approvedOrigin)) errors.push("approvedOrigin must be an https *.force.com or *.salesforce.com origin");
    const listName = typeof s.listName === "string" ? s.listName.trim() : "";
    if (!listName || /^[*%?\s]*$/.test(listName)) errors.push("listName must name one specific visible list");
    if (typeof s.purpose !== "string" || !s.purpose.trim()) errors.push("purpose is required");
    if (s.confirmedByUser !== true) errors.push("the user must explicitly confirm the scope (confirmedByUser === true)");
    if (s.organizationWide) errors.push("organisation-wide collection is not supported");
    if (!isBoundedInt(s.maxOpportunities, LIMITS.MAX_OPPORTUNITIES)) errors.push("maxOpportunities must be an integer from 1 to " + LIMITS.MAX_OPPORTUNITIES);
    if (!isBoundedInt(s.maxAccounts, LIMITS.MAX_ACCOUNTS)) errors.push("maxAccounts must be an integer from 1 to " + LIMITS.MAX_ACCOUNTS);
    if (!isBoundedInt(s.maxPages, LIMITS.MAX_PAGES)) errors.push("maxPages must be an integer from 1 to " + LIMITS.MAX_PAGES);
    if (!isBoundedInt(s.maxMinutes, LIMITS.MAX_MINUTES)) errors.push("maxMinutes must be an integer from 1 to " + LIMITS.MAX_MINUTES);
    if (errors.length) return { ok: false, errors, scope: null };
    return {
      ok: true,
      errors: [],
      scope: Object.freeze({
        approvedOrigin: s.approvedOrigin,
        listName,
        purpose: s.purpose.trim(),
        confirmedByUser: true,
        maxOpportunities: s.maxOpportunities,
        maxAccounts: s.maxAccounts,
        maxPages: s.maxPages,
        maxMinutes: s.maxMinutes,
      }),
    };
  }

  return { LIMITS, ID_PREFIX, isApprovedOrigin, checkSalesforceId, parseRecordUrl, assertNavigable, validateScope };
});
