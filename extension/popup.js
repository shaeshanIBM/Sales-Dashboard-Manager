const status = document.getElementById("status");
const cont = document.getElementById("cont");
const show = (p) => {
  if (!p) return;
  status.textContent = p.msg;
  cont.style.display = p.state === "confirm" ? "" : "none";
};

chrome.storage.local.get("progress").then((s) => show(s.progress));
chrome.storage.onChanged.addListener((c) => c.progress && show(c.progress.newValue));

async function start(withProducts) {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  status.textContent = "Starting...";
  chrome.runtime.sendMessage({ type: "start", tabId: tab.id, withProducts });
}
document.getElementById("opps").onclick = () => start(false);
document.getElementById("prod").onclick = () => start(true);
document.getElementById("stop").onclick = () => chrome.runtime.sendMessage({ type: "stop" });
cont.onclick = () => { cont.style.display = "none"; chrome.runtime.sendMessage({ type: "continue" }); };
