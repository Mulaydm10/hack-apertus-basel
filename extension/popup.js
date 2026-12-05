const $ = id => document.getElementById(id);
chrome.storage.local.get(["api", "session"], v => { $("api").value = v.api || "http://localhost:8077"; $("session").value = v.session || ""; });
$("go").onclick = async () => {
  await chrome.storage.local.set({ api: $("api").value.trim(), session: $("session").value.trim(), enabled: true });
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["content.js"] });
  chrome.tabs.sendMessage(tab.id, { type: "start" }); window.close();
};
