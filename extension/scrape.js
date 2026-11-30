// Self-contained: injected into Salesforce pages via chrome.scripting.executeScript.
// Reads the largest table on the page, scrolling down to load every row.
// Returns { headers, rows, links } where links[i] is the first link href in row i.
async function scrapeTable() {
  const text = (el) => (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
  // Lightning keeps previously visited pages hidden in the DOM, so only use tables that are actually on screen.
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    return typeof el.checkVisibility === "function" ? el.checkVisibility({ visibilityProperty: true, checkVisibilityCSS: true }) : el.offsetParent !== null;
  };
  const tables = [...document.querySelectorAll("table")].filter(visible);
  if (!tables.length) return { headers: [], rows: [], links: [], hints: [], url: location.href };
  const table = tables.sort((a, b) => b.querySelectorAll("tbody tr").length - a.querySelectorAll("tbody tr").length)[0];

  const headerCells = [...table.querySelectorAll("thead tr:last-child th, thead tr:last-child td")];
  const headers = headerCells.map((th, i) => {
    const label = th.getAttribute("aria-label") || th.getAttribute("title") || text(th);
    return label.replace(/^Sort by:?\s*/i, "").replace(/:\s*(Ascending|Descending).*$/i, "").trim() || `col_${i}`;
  });

  const readRows = () =>
    [...table.querySelectorAll("tbody tr")].map((tr) => ({
      cells: [...tr.querySelectorAll("th, td")].map(text),
      link: (tr.querySelector("a[href]") || {}).href || "",
      hint: ((tr.outerHTML.match(/\b006[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?\b/) || [])[0]) || "",
    }));

  let scroller = table.parentElement;
  while (scroller && scroller !== document.body) {
    const oy = getComputedStyle(scroller).overflowY;
    if ((oy === "auto" || oy === "scroll") && scroller.scrollHeight > scroller.clientHeight) break;
    scroller = scroller.parentElement;
  }
  if (!scroller || scroller === document.body) scroller = document.scrollingElement;

  const seen = new Map(); // drops duplicates caused by virtual scrolling
  const collect = () => readRows().forEach((r) => seen.set(r.cells.join("\u0001"), r));
  let stable = 0;
  for (let i = 0; i < 300 && stable < 3; i++) {
    const before = seen.size;
    collect();
    scroller.scrollTop = scroller.scrollHeight;
    await new Promise((r) => setTimeout(r, 700));
    collect();
    stable = seen.size === before ? stable + 1 : 0;
  }
  scroller.scrollTop = 0;

  const all = [...seen.values()];
  const keep = headers.map((h, i) => !h.startsWith("col_") || all.some((r) => r.cells[i]));
  return {
    headers: headers.filter((_, i) => keep[i]),
    rows: all.map((r) => r.cells.filter((_, i) => keep[i])),
    links: all.map((r) => r.link),
    hints: all.map((r) => r.hint),
    url: location.href,
  };
}
