/* CSS Begleiter: live form guide overlay.
   Reads the form the customer has open (labels, types, options: never the values of identity fields),
   asks the assistant (Apertus) for a step-by-step plan, and spotlights one field at a time.
   It never types identity data, never clicks send, never submits. Works on any form page: nothing is hard-coded per site. */
(() => {
  if (window.__cssaLoaded) return; window.__cssaLoaded = true;
  const EXT = typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.id;
  const H = location.hash.match(/cssassist=([\w-]*)/);
  if (H) sessionStorage.setItem("cssaSession", H[1] || "-");
  // the app link also says which assistant server the conversation lives on; only our own hosts are accepted
  const A = location.hash.match(/cssapi=([^&]+)/);
  const OURS = /^(https:\/\/[\w-]+\.vercel\.app|http:\/\/(localhost|127\.0\.0\.1|100\.80\.210\.100)(:\d+)?)$/;
  if (A) { try { const a = decodeURIComponent(A[1]).replace(/\/$/, ""); if (OURS.test(a)) sessionStorage.setItem("cssaApi", a); } catch (_) {} }
  const cfg = { api: window.CSSA_API || sessionStorage.getItem("cssaApi") || null, session: sessionStorage.getItem("cssaSession") || "" };

  const getCfg = () => new Promise(res => {
    if (!EXT) return res(cfg);
    chrome.storage.local.get(["api", "session", "enabled"], v => res({ api: cfg.api || v.api || "http://localhost:8077",
      session: cfg.session || v.session || "", enabled: v.enabled }));
  });
  const call = (api, path, body) => EXT
    ? new Promise((res, rej) => chrome.runtime.sendMessage({ type: "call", api, path, body }, r => r && r.ok ? res(r.data) : rej(r && r.error)))
    : fetch(api + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(r => r.json());
  const post = (api, body) => call(api, "/api/guide", body);

  // ---------------------------------------------------------------- reading the page (structure only)
  const visible = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 2 && r.height > 2 && s.visibility !== "hidden" && s.display !== "none" && !e.closest("#cssa-root"); };
  const txt = e => (e ? (e.innerText || e.textContent || "") : "").replace(/\s+/g, " ").trim();
  function labelOf(e) {
    if (e.labels && e.labels[0]) return txt(e.labels[0]);
    const al = e.getAttribute("aria-label"); if (al) return al;
    const lb = e.getAttribute("aria-labelledby"); if (lb) return lb.split(" ").map(i => txt(document.getElementById(i))).join(" ");
    if (e.placeholder) return e.placeholder;
    const fs = e.closest("fieldset"); if (fs && fs.querySelector("legend")) return txt(fs.querySelector("legend"));
    let p = e.parentElement; for (let i = 0; i < 3 && p; i++, p = p.parentElement) { const t = txt(p); if (t && t.length < 80) return t; }
    return e.name || e.id || "";
  }
  function hintOf(e) { const d = e.getAttribute("aria-describedby"); return d ? d.split(" ").map(i => txt(document.getElementById(i))).join(" ").slice(0, 120) : ""; }
  const SUBMIT = /^(weiter|senden|absenden|abschicken|bestellen|melden|best[aä]tigen|submit|send|next|continue|confirm|order|suivant|envoyer|continuer|valider|confirmer|commander|avanti|invia|continua|conferma|ordina)\b/i;

  let refs = new Map(), n = 0;
  function scan() {
    const out = [], seenRadio = new Set();
    const scope = document.querySelector("main form, form") ? [...document.querySelectorAll("form")] : [document.body];
    for (const root of scope) {
      for (const e of root.querySelectorAll("input, select, textarea, button, [role=combobox], [role=radiogroup]")) {
        if (!visible(e) && !(e.type === "radio" || e.type === "checkbox")) continue;
        const type = (e.getAttribute("type") || e.tagName).toLowerCase();
        if (["hidden", "reset", "image", "file"].includes(type)) continue;
        if (e.tagName === "BUTTON" || type === "submit") {
          const t = txt(e) || e.value || ""; if (!SUBMIT.test(t)) continue;
          out.push(reg(e, { kind: "button", label: t.slice(0, 40), type: "button" })); continue;
        }
        if (type === "radio") {
          if (!e.name || seenRadio.has(e.name)) continue; seenRadio.add(e.name);
          const group = [...root.querySelectorAll(`input[type=radio][name="${CSS.escape(e.name)}"]`)];
          const box = e.closest("fieldset, [role=radiogroup]") || group[0].parentElement.parentElement;
          out.push(reg(box, { kind: "field", type: "radio", label: labelOf(box.tagName === "FIELDSET" ? group[0] : box) || e.name,
            options: group.map(r => labelOf(r)), group: e.name })); continue;
        }
        const f = { kind: "field", type, label: labelOf(e).slice(0, 100), hint: hintOf(e) };
        if (e.tagName === "SELECT") f.options = [...e.options].map(o => o.text.trim()).filter(Boolean).slice(0, 15);
        out.push(reg(e, f));
      }
    }
    const cap = [...document.querySelectorAll("iframe[src*='recaptcha'][src*='anchor'], iframe[title*='reCAPTCHA']")].find(visible);
    if (cap) { const b = out.findIndex(f => f.kind === "button"); const c = reg(cap, { kind: "captcha", label: "captcha", type: "captcha" });
      b >= 0 ? out.splice(b, 0, c) : out.push(c); }
    return out;
  }
  function reg(el, f) { let r = el.dataset.cssaRef; if (!r) { r = "f" + (++n); el.dataset.cssaRef = r; } refs.set(r, el); return { ref: r, ...f }; }

  // ---------------------------------------------------------------- overlay UI
  const root = document.createElement("div"); root.id = "cssa-root";
  root.innerHTML = `<style>
  #cssa-root{all:initial}
  .cssa-spot{position:fixed;z-index:2147483000;pointer-events:none;border-radius:10px;box-shadow:0 0 0 9999px rgba(10,20,40,.55);
    outline:3px solid #00a6d6;transition:all .35s cubic-bezier(.2,.8,.2,1)}
  .cssa-spot:after{content:"";position:absolute;inset:-8px;border-radius:14px;border:2px solid #00a6d6;animation:cssap 1.4s infinite}
  @keyframes cssap{0%{opacity:.9;transform:scale(1)}100%{opacity:0;transform:scale(1.08)}}
  .cssa-bub{position:fixed;z-index:2147483001;width:330px;background:#fff;color:#14213d;border-radius:16px;padding:14px 16px 12px;
    font:15px/1.4 -apple-system,Segoe UI,Roboto,sans-serif;box-shadow:0 12px 40px rgba(0,0,0,.35);transition:all .35s cubic-bezier(.2,.8,.2,1)}
  .cssa-top{display:flex;align-items:center;gap:8px;margin-bottom:8px;font-size:12px;color:#5b6b8c}
  .cssa-av{width:26px;height:26px;border-radius:50%;background:linear-gradient(135deg,#003d6b,#00a6d6);color:#fff;display:grid;place-items:center;font-weight:700;font-size:13px}
  .cssa-x{margin-left:auto;cursor:pointer;font-size:18px;color:#8a96ad;background:none;border:0}
  .cssa-say{margin:2px 0 10px}
  .cssa-lock{display:inline-block;background:#eef2ff;color:#3b4cca;border-radius:8px;padding:2px 8px;font-size:12px;margin-bottom:8px}
  .cssa-sug{display:flex;align-items:center;gap:8px;background:#e6f6fb;border-radius:10px;padding:8px 10px;margin-bottom:10px}
  .cssa-sug b{flex:1}
  .cssa-btn{cursor:pointer;border:0;border-radius:9px;padding:7px 12px;font:600 13px sans-serif;background:#003d6b;color:#fff}
  .cssa-btn.g{background:#eef1f7;color:#14213d}
  .cssa-nav{display:flex;align-items:center;gap:8px}
  .cssa-prog{flex:1;height:5px;background:#eef1f7;border-radius:4px;overflow:hidden}.cssa-prog i{display:block;height:100%;background:#00a6d6;transition:width .4s}
  .cssa-meta{font-size:11px;color:#8a96ad;margin-top:8px}
  .cssa-voice{display:flex;gap:8px;margin:4px 0 10px}.cssa-voice .cssa-btn{flex:1}
  .cssa-mic.on{background:#d92d20;color:#fff}.cssa-heard{font-size:12px;color:#5b6b8c;font-style:italic;margin:-4px 0 8px}
  .cssa-ans{background:#eef6fb;border-radius:10px;padding:8px 10px;margin:0 0 10px;font-size:14px}
  @media (max-width:600px){.cssa-bub{left:0!important;right:0!important;top:auto!important;bottom:0!important;width:auto!important;border-radius:18px 18px 0 0;padding-bottom:18px}}
  </style><div class="cssa-spot" hidden></div><div class="cssa-bub" hidden></div>`;
  document.documentElement.appendChild(root);
  const spot = root.querySelector(".cssa-spot"), bub = root.querySelector(".cssa-bub");
  let plan = null, i = 0, sig = "", conf = null, speakOn = sessionStorage.getItem("cssaVoice") === "1", busy = false, done = new Set();
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function place() {
    if (!plan || !plan.steps[i]) return;
    const el = refs.get(plan.steps[i].ref); if (!el) return;
    const r = el.getBoundingClientRect(), pad = 6;
    Object.assign(spot.style, { left: r.left - pad + "px", top: r.top - pad + "px", width: r.width + 2 * pad + "px", height: r.height + 2 * pad + "px" });
    // below the field if it fits (never over the neighbouring fields), else above, else to the side
    const bw = 330, bh = bub.offsetHeight || 180, left0 = Math.max(10, Math.min(innerWidth - bw - 10, r.left));
    let left = left0, top;
    if (r.bottom + 16 + bh < innerHeight) top = r.bottom + 16;
    else if (r.top - 16 - bh > 0) top = r.top - 16 - bh;
    else { left = r.right + 18 + bw < innerWidth ? r.right + 18 : Math.max(10, r.left - bw - 18); top = Math.max(10, Math.min(innerHeight - bh - 10, r.top)); }
    Object.assign(bub.style, { left: left + "px", top: top + "px" });
  }
  // ---------------------------------------------------------------- voice guide
  // speakHook: the team's own TTS plugs in here later (window.CSSA_TTS = async (text, lang) => audioUrl). Browser voice until then.
  let speaking = false, rec = null, listening = false, heard = "", answer = "";
  const LOC = { de: "de-CH", fr: "fr-CH", it: "it-CH", en: "en-GB" };
  async function say(t) {
    if (!speakOn || !t) return;
    stopRec(); speaking = true;
    const done = () => { speaking = false; if (listening) startRec(); };
    try {
      if (window.CSSA_TTS) { const url = await window.CSSA_TTS(t, plan.lang); const a = new Audio(url); a.onended = done; a.onerror = done; await a.play(); return; }
    } catch (_) {}
    if (!window.speechSynthesis) return done();
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(t.replace(/[«»]/g, "")); u.lang = LOC[plan.lang] || "de-CH"; u.rate = 1.0;
    u.onend = done; u.onerror = done; speechSynthesis.speak(u);
  }
  const CMD = [
    ["next", /^(weiter|wiiter|n[aä]chst\w*|ok(ay)?|fertig|erledigt|gemacht|next|done|continue|suivant|continuer|c.?est fait|fait|avanti|fatto|prossimo|ok fatto)\b/i],
    ["back", /^(zur[uü]ck|zrugg|back|previous|retour|pr[eé]c[eé]dent|indietro)\b/i],
    ["again", /^(nochmal|nomal|wiederhol\w*|repeat|again|r[eé]p[eé]te\w*|encore|ripeti\w*|di nuovo)\b/i],
    ["fill", /^(einsetzen|übernehmen|uebernehmen|ja bitte|ja|yes|fill( it)?( in)?|oui|ins[eé]rer|s[iì]|inserisci)\b/i],
    ["quiet", /^(stopp?|leise|ruhe|still|silence|tais.?toi|basta|silenzio|quiet)\b/i],
  ];
  function startRec() {
    const R = window.SpeechRecognition || window.webkitSpeechRecognition; if (!R || speaking) return;
    try { rec = new R(); } catch (_) { return; }
    rec.lang = LOC[plan && plan.lang] || "de-CH"; rec.interimResults = false; rec.maxAlternatives = 1;
    rec.onresult = e => { const t = (e.results[0][0].transcript || "").trim(); if (t) onHeard(t); };
    rec.onend = () => { rec = null; if (listening && !speaking) setTimeout(startRec, 250); };
    rec.onerror = ev => { if (ev.error === "not-allowed") { listening = false; show(); } };
    try { rec.start(); } catch (_) {}
  }
  function stopRec() { if (rec) { const r = rec; rec = null; try { r.onend = null; r.abort(); } catch (_) {} } }
  async function onHeard(t) {
    heard = t; const low = t.toLowerCase();
    const c = (CMD.find(([, rx]) => rx.test(low)) || [])[0];
    if (c === "next") { act("next"); return; }
    if (c === "back") { act("back"); return; }
    if (c === "again") { answer = ""; show(); return; }
    if (c === "fill" && plan.steps[i] && plan.steps[i].suggest) { act("fill"); return; }
    if (c === "quiet") { speakOn = false; listening = false; stopRec(); speechSynthesis && speechSynthesis.cancel(); show(); return; }
    // privacy: a number being read out (customer number, birth date) never leaves the page
    if (/\d[\d .'-]{4,}\d/.test(t) || /\b\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4}\b/.test(t)) {
      answer = { de: "Bitte sagen Sie mir keine Nummern oder Ihr Geburtsdatum. Tippen Sie sie selbst ins Feld.",
                 fr: "Ne me dictez pas de numéros ni votre date de naissance. Tapez-les vous-même.",
                 en: "Please don't read numbers or your birth date out to me. Type them into the field yourself.",
                 it: "Non mi detti numeri né la data di nascita. Li inserisca lei nel campo." }[plan.lang] || "";
      heard = "…"; renderBub(); say(answer); return;
    }
    // anything else is a question: ask the assistant (same conversation), answer here, then back to the field
    answer = "…"; renderBub();
    try {
      const r = await call(conf.api, "/api/turn", { text: t, session: conf.session || null, channel: "guide" });
      if (r && r.session && !conf.session) conf.session = r.session;
      answer = (r && r.text) || ""; renderBub(); say(answer);
    } catch (_) { answer = ""; renderBub(); }
  }
  function act(a) {
    answer = ""; heard = "";
    if (a === "next") { done.add(plan.steps[i].ref); i++; show(); }
    if (a === "back") { i--; show(); }
    if (a === "fill") { fill(plan.steps[i]); setTimeout(() => { done.add(plan.steps[i].ref); i++; show(); }, 500); }
  }
  function show() {
    if (!plan || !plan.steps.length) { spot.hidden = bub.hidden = true; return; }
    i = Math.max(0, Math.min(i, plan.steps.length - 1));
    const s = plan.steps[i], el = refs.get(s.ref);
    if (!el || !el.isConnected) { rescan(true); return; }
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    spot.hidden = bub.hidden = false;
    const L = { de: ["Weiter", "Zurück", "Einsetzen", "Vorschlag aus unserem Gespräch", "Privat · bleibt bei Ihnen", "Schritt"],
                fr: ["Suivant", "Retour", "Insérer", "Proposition de notre échange", "Privé · reste chez vous", "Étape"],
                en: ["Next", "Back", "Fill in", "From our conversation", "Private · stays with you", "Step"],
                it: ["Avanti", "Indietro", "Inserisci", "Dalla nostra conversazione", "Privato · resta a lei", "Passo"] }[plan.lang] || [];
    renderBub();
    requestAnimationFrame(place); setTimeout(place, 400);
    if (s.kind === "field" && el.focus && !s.private) try { el.focus({ preventScroll: true }); } catch (_) {}
    say(s.say + (s.suggest ? " " + ({ de: "Vorschlag", fr: "Proposition", en: "Suggestion", it: "Proposta" }[plan.lang] || "") + ": " + s.suggest : ""));
  }
  function renderBub() {
    const s = plan.steps[i]; if (!s) return;
    const L = { de: ["Weiter", "Zurück", "Einsetzen", "Vorschlag aus unserem Gespräch", "Privat · bleibt bei Ihnen", "Schritt", "🔊 Mit Stimme führen", "Sagen Sie «weiter», «zurück», «nochmal» – oder stellen Sie eine Frage."],
                fr: ["Suivant", "Retour", "Insérer", "Proposition de notre échange", "Privé · reste chez vous", "Étape", "🔊 Guidage vocal", "Dites « suivant », « retour », « encore » – ou posez une question."],
                en: ["Next", "Back", "Fill in", "From our conversation", "Private · stays with you", "Step", "🔊 Guide me by voice", "Say “next”, “back”, “again” – or ask a question."],
                it: ["Avanti", "Indietro", "Inserisci", "Dalla nostra conversazione", "Privato · resta a lei", "Passo", "🔊 Guida vocale", "Dica «avanti», «indietro», «ripeti» – o faccia una domanda."] }[plan.lang] || [];
    const mic = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
    bub.innerHTML = `<div class="cssa-top"><span class="cssa-av">A</span><span>CSS Begleiter · Apertus</span>
      ${mic && speakOn ? `<button class="cssa-x cssa-mic ${listening ? "on" : ""}" data-a="mic" title="Zuhören">🎙</button>` : ""}
      <button class="cssa-x" data-a="speak" title="Vorlesen">${speakOn ? "🔊" : "🔈"}</button><button class="cssa-x" data-a="close">×</button></div>
      ${!speakOn ? `<div class="cssa-voice"><button class="cssa-btn" data-a="voice">${L[6]}</button></div>` : ""}
      ${speakOn && listening ? `<div class="cssa-heard">${heard ? "«" + esc(heard) + "»" : esc(L[7])}</div>` : ""}
      ${answer ? `<div class="cssa-ans">${esc(answer)}</div>` : ""}
      ${i === 0 && plan.intro ? `<div class="cssa-meta" style="margin:0 0 6px">${esc(plan.intro)}</div>` : ""}
      ${s.private ? `<span class="cssa-lock">🔒 ${L[4]}</span>` : ""}
      <div class="cssa-say">${esc(s.say)}</div>
      ${s.suggest ? `<div class="cssa-sug"><span style="font-size:11px;color:#00708f">${L[3]}:</span><b>${esc(s.suggest)}</b><button class="cssa-btn" data-a="fill">${L[2]}</button></div>` : ""}
      <div class="cssa-nav"><button class="cssa-btn g" data-a="back">‹</button><div class="cssa-prog"><i style="width:${Math.round(100 * (i + 1) / plan.steps.length)}%"></i></div>
      <span style="font-size:12px;color:#5b6b8c">${L[5]} ${i + 1}/${plan.steps.length}</span>${s.kind === "button" || s.kind === "link" ? "" : `<button class="cssa-btn" data-a="next">${L[0]} ›</button>`}</div>`;
  }
  function fill(s) {   // only non-private values the caller already said in the chat, and only when the customer clicks
    const el = refs.get(s.ref); if (!el || s.private || !s.suggest) return;
    const want = s.suggest.toLowerCase();
    if (el.tagName === "SELECT") { const o = [...el.options].find(o => o.text.toLowerCase().includes(want) || want.includes(o.text.toLowerCase().trim()));
      if (o) el.value = o.value; }
    else if (s.kind === "field" && el.querySelectorAll && el.querySelector("input[type=radio]")) {
      const r = [...el.querySelectorAll("input[type=radio]")].find(r => labelOf(r).toLowerCase().includes(want)); if (r) r.click(); return; }
    else { const set = Object.getOwnPropertyDescriptor(el.__proto__, "value"); set && set.set ? set.set.call(el, s.suggest) : (el.value = s.suggest); }
    el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true }));
  }
  bub.addEventListener("click", ev => { const a = ev.target.closest("[data-a]")?.dataset.a; if (!a) return;
    if (a === "next" || a === "back" || a === "fill") act(a);
    if (a === "voice") { speakOn = true; listening = true; sessionStorage.setItem("cssaVoice", "1"); show(); }
    if (a === "mic") { listening = !listening; listening ? startRec() : stopRec(); renderBub(); }
    if (a === "speak") { speakOn = !speakOn; if (!speakOn) { listening = false; stopRec(); window.speechSynthesis && speechSynthesis.cancel(); } show(); }
    if (a === "close") { stop(); } });
  // advance when the customer finishes the field themselves (we only check "filled or not" for private fields)
  document.addEventListener("change", ev => { if (!plan) return; const s = plan.steps[i]; const el = s && refs.get(s.ref);
    if (el && (el === ev.target || el.contains(ev.target)) && s.kind === "field") { done.add(s.ref); setTimeout(() => { i++; show(); }, 350); } }, true);
  addEventListener("scroll", place, true); addEventListener("resize", place);

  async function rescan(force) {
    if (busy) return;
    const fields = scan(); const s2 = fields.map(f => f.ref + f.label).join("|") || location.pathname;
    if (!force && s2 === sig) return; sig = s2;
    let links = [];
    if (!fields.some(f => f.kind === "field")) {   // no form here: offer the way to it
      links = [...document.querySelectorAll("a[href]")].filter(a => visible(a) && !a.closest("header, footer, nav") && txt(a).length > 2)
        .slice(0, 60).map(a => reg(a, { kind: "link", label: txt(a).slice(0, 80), href: a.href }));
    }
    if (!fields.length && !links.length) { plan = null; show(); return; }
    busy = true;
    bub.hidden = false; spot.hidden = true;
    Object.assign(bub.style, { left: "auto", right: "20px", top: "20px" }); bub.style.left = (innerWidth - 350) + "px";
    bub.innerHTML = `<div class="cssa-top"><span class="cssa-av">A</span><span>CSS Begleiter · Apertus</span></div><div class="cssa-say">Ich lese das Formular …</div>`;
    try {
      const page = { url: location.origin + location.pathname, title: document.title, lang: document.documentElement.lang,
        headings: [...document.querySelectorAll("h1,h2,h3")].filter(visible).map(txt).slice(0, 6), fields, links, session: conf.session };
      plan = await post(conf.api, page);
      const first = plan.steps.findIndex(s => !done.has(s.ref)); i = first < 0 ? 0 : first;
    } catch (e) { bub.innerHTML = `<div class="cssa-say">Assistent nicht erreichbar.</div>`; plan = null; }
    busy = false; show();
  }
  let mo = null;
  function stop() { listening = false; stopRec(); window.speechSynthesis && speechSynthesis.cancel(); spot.hidden = bub.hidden = true; plan = null; mo && mo.disconnect(); window.__cssaLoaded = false; root.remove(); }
  async function start() {
    conf = await getCfg(); if (!conf.api) return;
    await rescan(true);
    let t = null; mo = new MutationObserver(() => { clearTimeout(t); t = setTimeout(() => rescan(false), 700); });
    mo.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["style", "class", "hidden"] });
  }
  window.CSSA = { start, stop, rescan, get plan() { return plan; }, heard: onHeard };
  if (!EXT || H || cfg.session) start();
  else chrome.storage.local.get(["enabled"], v => v.enabled && start());
  if (EXT) chrome.runtime.onMessage.addListener(m => { if (m && m.type === "start") start(); });
})();
