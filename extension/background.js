importScripts("scrape.js");

const RECEIVER = "http://127.0.0.1:8502/data";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let stopRequested = false;
let confirmed = false; // set when the user clicks "Continue" on a large list

function setProgress(msg, state = "running") {
  return chrome.storage.local.set({ progress: { state, msg, t: Date.now() } });
}

const toRecords = (t) => t.rows.map((row) => Object.fromEntries(t.headers.map((h, i) => [h, row[i] ?? ""])));

function oppId(record, link, hint) {
  const m = (link || "").match(/\/Opportunity\/(006[A-Za-z0-9]{12,15})/);
  if (m) return m[1];
  if (hint) return hint;
  for (const v of Object.values(record)) {
    const x = String(v).match(/\b(006[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?)\b/);
    if (x) return x[1];
  }
  return "";
}

async function scrapeProducts(winTabId, origin, id) {
  await chrome.tabs.update(winTabId, { url: `${origin}/lightning/r/Opportunity/${id}/related/OpportunityLineItems/view` });
  await sleep(2500);
  for (let i = 0; i < 20; i++) {
    const [res] = await chrome.scripting
      .executeScript({
        target: { tabId: winTabId },
        func: () => ({
          rows: document.querySelectorAll("table tbody tr").length,
          empty: /No items to display|No records to display|You don.t have any/i.test(document.body.innerText),
        }),
      })
      .catch(() => [null]);
    if (res && res.result) {
      if (res.result.rows > 0) break;
      if (res.result.empty) return { headers: [], rows: [] };
    }
    await sleep(1000);
  }
  await sleep(500);
  const [out] = await chrome.scripting.executeScript({ target: { tabId: winTabId }, func: scrapeTable });
  return out.result || { headers: [], rows: [] };
}

async function run(tabId, withProducts) {
  await setProgress("Reading the opportunities table (scrolling to load all rows)...");
  const tab = await chrome.tabs.get(tabId);
  const origin = new URL(tab.url).origin;
  const results = await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, func: scrapeTable });
  const best = results.map((r) => r.result).filter(Boolean).sort((a, b) => b.rows.length - a.rows.length)[0];
  if (!best || !best.rows.length) throw new Error("No table found on this page. Open the opportunities list or report first.");

  const opportunities = toRecords(best);
  opportunities.forEach((rec, i) => (rec._oppId = oppId(rec, best.links[i], best.hints[i])));

  let products = [];
  if (withProducts) {
    const withId = opportunities.filter((o) => o._oppId);
    if (!withId.length) {
      throw new Error(
        "Could not find opportunity IDs in the table, so product lines can't be opened.\n" +
        `Page: ${best.url}\nColumns: ${best.headers.join(", ")}\nFirst row link: ${best.links[0] || "(none)"}\n` +
        "Tip: open the same Opportunities list you used before (it has an 'Opportunity Legacy Id' column), or add that column to this view."
      );
    }
    if (withId.length > 60 && !confirmed) {
      await setProgress(
        `This list has ${withId.length} opportunities (e.g. ${withId.slice(0, 3).map((o) => o["Opportunity Name"] || o._oppId).join("; ")}).\n` +
        `Reading each one's products takes about ${Math.ceil((withId.length * 5) / 60)} minutes.\n` +
        `Is that the list you meant? If not, open a smaller list (for example your own opportunities) and start again.\n` +
        `If it is, click "Continue with all ${withId.length}".`, "confirm");
      pending = { tabId, withProducts };
      return;
    }
    confirmed = false;
    stopRequested = false;
    const win = await chrome.windows.create({ url: "about:blank", focused: false, width: 1000, height: 750 });
    const winTabId = win.tabs[0].id;
    let empty = 0;
    try {
      for (let i = 0; i < withId.length; i++) {
        if (stopRequested) throw new Error(`Stopped by you after ${i} of ${withId.length} opportunities. Nothing was sent.`);
        const o = withId[i];
        await setProgress(`Reading product lines ${i + 1}/${withId.length}: ${o["Opportunity Name"] || o._oppId}\n(a small window is opening each opportunity - please leave it)`);
        let t;
        try {
          t = await scrapeProducts(winTabId, origin, o._oppId);
        } catch (e) {
          t = { headers: [], rows: [] };
        }
        if (!t.rows.length) empty++;
        toRecords(t).forEach((p) => products.push({ ...p, _oppId: o._oppId }));
      }
    } finally {
      chrome.windows.remove(win.id).catch(() => {});
    }
    await setProgress(`Read ${products.length} product lines (${empty} opportunities had none).\nSending to dashboard...`);
  } else {
    await setProgress(`Found ${opportunities.length} rows. Sending to dashboard...`);
  }

  const r = await fetch(RECEIVER, { method: "POST", body: JSON.stringify({ opportunities, products }) });
  if (!r.ok) throw new Error("Dashboard did not accept the data.");
  const cols = products.length ? `\nProduct columns: ${Object.keys(products[0]).filter((k) => k !== "_oppId").join(", ")}` : "";
  await setProgress(`Done: ${opportunities.length} opportunities, ${products.length} product lines sent.${cols}\nNow press Refresh in the dashboard.`, "done");
}

let pending = null;
const fail = (e) =>
  setProgress("Error: " + e.message + (String(e).includes("Failed to fetch") ? "\nIs the dashboard running with 'Browser extension' selected?" : ""), "error");

chrome.runtime.onMessage.addListener((m, _sender, sendResponse) => {
  if (m.type === "stop") {
    stopRequested = true;
    pending = null;
    setProgress("Stopping...", "running");
    sendResponse({ ok: true });
    return;
  }
  if (m.type === "continue" && pending) {
    confirmed = true;
    const p = pending;
    pending = null;
    run(p.tabId, p.withProducts).catch(fail);
    sendResponse({ ok: true });
    return;
  }
  if (m.type === "start") {
    stopRequested = false;
    confirmed = false;
    pending = null;
    run(m.tabId, m.withProducts).catch((e) =>
      setProgress("Error: " + e.message + (String(e).includes("Failed to fetch") ? "\nIs the dashboard running with 'Browser extension' selected?" : ""), "error")
    );
    sendResponse({ ok: true });
  }
});
