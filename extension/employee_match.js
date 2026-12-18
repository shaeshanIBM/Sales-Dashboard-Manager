// Configured-employee name matching (Milestone 5.2R). A faithful JavaScript port of dashboard/membership.py
// (normalize_name + EmployeeMatcher). Python and JavaScript parity is verified by tests/test_team_matching_parity.py.
//
// Rules (identical to Python): Unicode NFKD, strip combining marks (category Mn), lowercase, every whitespace character
// collapsed to one space, trimmed; EXACT normalised full-name match against display names and explicit aliases only.
// First-name-only and partial matches are rejected. No network, no DOM.
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SFEmployeeMatch = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  // Python's str.isspace() set (what re's \s matches on str); JavaScript's \s differs (U+FEFF yes, U+001C-1F / U+0085 no).
  const PY_SPACE = /[\t\n\v\f\r\u001c-\u001f \u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+/g;

  function normalizeName(name) {
    if (name === null || name === undefined) return "";
    const s = typeof name === "string" ? name : String(name);
    return s.normalize("NFKD").replace(/\p{Mn}/gu, "").toLowerCase().replace(PY_SPACE, " ").replace(/^ | $/g, "");
  }

  // employees: [{ employee_id, display_name, aliases?, salesforce_user_id? }]. Throws on the same configuration
  // conflicts as the Python EmployeeMatcher (duplicate id, empty display name, duplicate normalised name/alias).
  function createMatcher(employees) {
    const list = [];
    const byId = new Map();
    const lookup = new Map();
    const seenIds = new Set();
    (employees || []).forEach((emp) => {
      if (!emp || typeof emp.employee_id !== "string" || !emp.employee_id) throw new Error("Employee employee_id must be a non-empty string");
      if (seenIds.has(emp.employee_id)) throw new Error("Duplicate employee identifier found in configuration: '" + emp.employee_id + "'");
      seenIds.add(emp.employee_id);
      const normDisplay = normalizeName(emp.display_name);
      if (!normDisplay) throw new Error("Employee '" + emp.employee_id + "' has an empty or whitespace-only display name");
      if (lookup.has(normDisplay)) {
        throw new Error("Configuration conflict: normalized display name '" + normDisplay + "' for employee '" + emp.employee_id + "' conflicts with existing employee '" + lookup.get(normDisplay).employee_id + "'");
      }
      lookup.set(normDisplay, emp);
      (emp.aliases || []).forEach((alias) => {
        const normAlias = normalizeName(alias);
        if (!normAlias) return;
        const existing = lookup.get(normAlias);
        if (existing) {
          if (existing.employee_id !== emp.employee_id) {
            throw new Error("Configuration conflict: normalized alias '" + normAlias + "' for employee '" + emp.employee_id + "' conflicts with employee '" + existing.employee_id + "'");
          }
        } else lookup.set(normAlias, emp);
      });
      list.push(emp);
      byId.set(emp.employee_id, emp);
    });

    const matchName = (raw) => {
      const n = normalizeName(raw);
      return n ? lookup.get(n) || null : null;
    };
    // Sorted unique employee ids (code-point order, like Python's sorted() on str).
    const matchEmployeeIds = (names) => {
      const ids = new Set();
      (names || []).forEach((n) => {
        const e = matchName(n);
        if (e) ids.add(e.employee_id);
      });
      return [...ids].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
    };
    return { employees: list.slice(), matchName, matchEmployeeIds, getById: (id) => byId.get(id) || null };
  }

  return { normalizeName, createMatcher };
});
