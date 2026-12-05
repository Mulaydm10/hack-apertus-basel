// Calls the assistant from the extension context, so the page's own security rules don't block it.
chrome.runtime.onMessage.addListener((m, _s, reply) => {
  if (!m || m.type !== "call") return;
  fetch(m.api + m.path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(m.body) })
    .then(r => r.json()).then(d => reply({ ok: true, data: d })).catch(e => reply({ ok: false, error: String(e) }));
  return true;
});
