"""Dialect listening test with live model reveal. stdlib only. Run: python server.py  (port 8099).

Set A: 10 ASGDTS clips (speakers never used to train the classifier). Set B: the 10 organiser recordings.
After each answer the page reveals: listener's guess, the 6-region classifier (hint), the Bern detector, the truth.
Truth and predictions are only sent AFTER an answer is saved (blind until then). Results table: /results
"""
import html
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
PORT = 8099
REGIONS = ["Basel", "Bern", "Innerschweiz", "Ostschweiz", "Wallis", "Zürich", "Französisch"]
MODEL_REGIONS = set(REGIONS) - {"Französisch"}  # the 6-region classifier knows no French
DK = "Weiss nicht"
SETS = {"A": "Set 1 · 10 Dialekt-Aufnahmen (Sprecher, die das Modell nie gehört hat)",
        "B": "Set 2 · 10 Aufnahmen der Organisatoren (Hack Apertus Testset)"}
LOCK = threading.Lock()
esc = html.escape


def load(name, default):
    try:
        return json.loads((HERE / name).read_text(encoding="utf-8"))
    except Exception:
        return default


def manifest(s=None):
    clips = load("manifest.json", {"clips": []})["clips"]
    return [c for c in clips if s is None or c.get("set", "A") == s]


def reveal(clip):
    p = load("predictions.json", {}).get(clip["clip_id"], {})
    t = clip["true_region"]
    return {"truth": t,
            "model": p.get("pred"), "model_conf": p.get("conf"),
            "model_ok": (p.get("pred") == t) if t in MODEL_REGIONS else None,
            "bern": p.get("bern"), "p_bern": p.get("p_bern"),
            "bern_ok": (bool(p.get("bern")) == (t == "Bern")) if "bern" in p else None}


CSS = """body{font-family:-apple-system,Segoe UI,Helvetica,sans-serif;max-width:900px;margin:2em auto;padding:0 1em;color:#222}
h1{font-size:1.5em}button,input{font-size:1em;padding:.5em .9em}button{cursor:pointer;border:1px solid #888;border-radius:6px;background:#f3f3f3}
button.sel{background:#2563eb;color:#fff;border-color:#2563eb}.opts button{margin:.25em}.card{border:1px solid #ddd;border-radius:10px;padding:1.2em;margin:1em 0}
audio{width:100%;margin:.8em 0}table{border-collapse:collapse;width:100%;font-size:.92em}th,td{border:1px solid #ccc;padding:.4em .6em;text-align:left}
th{background:#f0f0f0}.ok{background:#d4f4dd}.bad{background:#f9d6d6}.na{background:#eee;color:#666}.muted{color:#666;font-size:.9em}
.big{font-size:1.1em}.setbtn{display:block;margin:.6em 0;width:100%;text-align:left}.rv td:first-child{width:38%;font-weight:600}"""

PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dialekt-Test</title><style>%s</style></head><body><div id="app"></div><script>
const REG=%s, DK=%s, SETS=%s;
const app=document.getElementById('app');
let name='',set='A',clips=[],i=0,guess=null,conf='sure',score={me:0,model:0,modelN:0,bern:0,n:0};
function shuffle(a){for(let k=a.length-1;k>0;k--){const j=Math.floor(Math.random()*(k+1));[a[k],a[j]]=[a[j],a[k]];}return a;}
function esc(s){return String(s).replace(/[&<>"]/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[m]));}
function start(){
 let h='<h1>Welche Mundart ist das?</h1><p>Du h&ouml;rst 10 Aufnahmen und tippst die Region. Nach jeder Antwort siehst du, was unser Modell geh&ouml;rt hat. / Listen, guess the dialect region, then see what our model heard.</p>'+
  '<p><input id="n" placeholder="Spitzname / nickname"></p>';
 for(const k in SETS) h+='<button class="setbtn big" data-s="'+k+'">'+esc(SETS[k])+'</button>';
 app.innerHTML=h;
 document.querySelectorAll('.setbtn').forEach(b=>b.onclick=async()=>{name=document.getElementById('n').value.trim();if(!name)return alert('Bitte Spitzname eingeben');
  set=b.dataset.s;const r=await fetch('/api/clips?set='+set);clips=shuffle(await r.json());i=0;score={me:0,model:0,modelN:0,bern:0,n:0};show();});}
function show(){
 if(i>=clips.length){
  app.innerHTML='<h1>Fertig! / Done!</h1><table class="big"><tr><th></th><th>richtig / correct</th></tr>'+
   '<tr><td>Du / you (Region)</td><td>'+score.me+' / '+score.n+'</td></tr>'+
   '<tr><td>Modell (Region, nur Hinweis)</td><td>'+score.model+' / '+score.modelN+'</td></tr>'+
   '<tr><td>Modell: Bern-Detektor (Bern oder nicht?)</td><td>'+score.bern+' / '+score.n+'</td></tr></table>'+
   '<p><button onclick="start()">Nochmal / other set</button> <a href="/results">Alle Resultate</a></p>';return;}
 guess=null;conf='sure';const c=clips[i];
 app.innerHTML='<p class="muted">'+esc(SETS[set])+' &middot; Clip '+(i+1)+' / '+clips.length+' &middot; '+esc(name)+'</p><div class="card"><audio controls autoplay src="/'+c.file+'"></audio><div class="opts" id="o"></div>'+
  '<p>Sicherheit: <button id="c1" class="sel">sicher / sure</button> <button id="c2">unsicher / unsure</button></p><p><button id="nx" disabled class="big">Antworten / Submit</button></p></div><div id="rv"></div>';
 const o=document.getElementById('o');
 REG.concat([DK]).forEach(g=>{const b=document.createElement('button');b.textContent=g==DK?DK+' / don\\'t know':g;b.onclick=()=>{guess=g;[...o.children].forEach(x=>x.classList.remove('sel'));b.classList.add('sel');document.getElementById('nx').disabled=false;};o.appendChild(b);});
 const c1=document.getElementById('c1'),c2=document.getElementById('c2');
 c1.onclick=()=>{conf='sure';c1.classList.add('sel');c2.classList.remove('sel');};c2.onclick=()=>{conf='unsure';c2.classList.add('sel');c1.classList.remove('sel');};
 document.getElementById('nx').onclick=async()=>{
  const r=await fetch('/api/answer',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:name,clip_id:c.clip_id,guess:guess,confidence:conf})});
  const v=await r.json(); if(!v.ok) return alert('Fehler beim Speichern');
  o.querySelectorAll('button').forEach(b=>b.disabled=true);document.getElementById('nx').style.display='none';
  const meOk=guess==v.truth; score.n++; if(meOk) score.me++; if(v.model_ok!==null){score.modelN++; if(v.model_ok) score.model++;} if(v.bern_ok) score.bern++;
  const cls=x=>x===null?'na':(x?'ok':'bad'), mark=x=>x===null?'':(x?' ✓':' ✗');
  const modelTxt=v.model_ok===null?esc(v.model)+' ('+Number(v.model_conf).toFixed(2)+') &mdash; kennt kein Franz&ouml;sisch':esc(v.model)+' ('+Number(v.model_conf).toFixed(2)+')'+mark(v.model_ok);
  document.getElementById('rv').innerHTML='<div class="card"><table class="rv big">'+
   '<tr><td>Richtig ist / truth</td><td><b>'+esc(v.truth)+'</b></td></tr>'+
   '<tr class="'+cls(meOk)+'"><td>Du / you</td><td>'+esc(guess)+mark(meOk)+'</td></tr>'+
   '<tr class="'+cls(v.model_ok)+'"><td>Modell: Region (6 Regionen, Hinweis)</td><td>'+modelTxt+'</td></tr>'+
   '<tr class="'+cls(v.bern_ok)+'"><td>Modell: Bern-Detektor</td><td>'+(v.bern?'Bern':'nicht Bern')+' (p='+Number(v.p_bern).toFixed(2)+', Schwelle 0.7)'+mark(v.bern_ok)+'</td></tr>'+
   '</table><p><button id="next" class="big">Weiter / Next</button></p></div>';
  document.getElementById('next').onclick=()=>{i++;show();};};}
start();
</script></body></html>"""


def section(set_id):
    clips = manifest(set_id)
    answers = [a for a in load("answers.json", []) if a.get("set", "A") == set_id]
    preds = load("predictions.json", {})
    names = sorted({a["name"] for a in answers})
    amap = {(a["name"], a["clip_id"]): a for a in answers}
    tot = {n: [0, 0] for n in names}
    mod, mb, hb = [0, 0], [0, 0], [0, 0]
    rows = []
    for c in clips:
        t = c["true_region"]
        cells = ""
        for n in names:
            a = amap.get((n, c["clip_id"]))
            if not a:
                cells += '<td class="na">-</td>'
                continue
            g, ok = a["guess"], a["guess"] == t
            tot[n][1] += 1
            tot[n][0] += ok
            if g != DK:
                hb[1] += 1
                hb[0] += (g == "Bern") == (t == "Bern")
            u = " (?)" if a.get("confidence") == "unsure" else ""
            cells += f'<td class="{"ok" if ok else "bad"}">{"✓" if ok else "✗"} {esc(g)}{u}</td>'
        p = preds.get(c["clip_id"], {})
        if p and t in MODEL_REGIONS:
            ok = p["pred"] == t
            mod[1] += 1
            mod[0] += ok
            pc = f'<td class="{"ok" if ok else "bad"}">{"✓" if ok else "✗"} {esc(p["pred"])} ({float(p["conf"]):.2f})</td>'
        elif p:
            pc = f'<td class="na">{esc(p["pred"])} (n/a: French)</td>'
        else:
            pc = '<td class="na">pending</td>'
        if "bern" in p:
            okb = bool(p["bern"]) == (t == "Bern")
            mb[1] += 1
            mb[0] += okb
            pc += f'<td class="{"ok" if okb else "bad"}">{"Bern" if p["bern"] else "not Bern"} ({float(p["p_bern"]):.2f})</td>'
        else:
            pc += '<td class="na">pending</td>'
        rows.append(f'<tr><td>{c["clip_id"]}</td><td><b>{esc(t)}</b></td>{cells}{pc}</tr>')
    pct = lambda a, b: f"{a}/{b} ({100 * a / b:.0f}%)" if b else "-"
    head = "".join(f"<th>{esc(n)}</th>" for n in names)
    summ = '<tr><th colspan="2">Accuracy</th>' + "".join(f"<th>{pct(*tot[n])}</th>" for n in names) + \
           f"<th>{pct(*mod)}</th><th>{pct(*mb)}</th></tr>"
    return f"""<h2>{esc(SETS[set_id])}</h2>
<table><tr><th>Clip</th><th>True</th>{head}<th>Model: region (hint)</th><th>Model: Bern?</th></tr>{"".join(rows)}{summ}</table>
<p><b>Bern or not?</b> Humans {pct(*hb)} · Model Bern detector {pct(*mb)} &nbsp;|&nbsp; <b>Region:</b> model {pct(*mod)}
<span class="muted">(region accuracy over Swiss German clips only; (?) = listener unsure)</span></p>"""


def results_page():
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Results</title><style>{CSS}</style></head><body>
<h1>Results</h1>{section("A")}{section("B")}<p><a href="/">back</a></p></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="text/html; charset=utf-8"):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        p = unquote(u.path)
        if p == "/":
            self.send(200, PAGE % (CSS, json.dumps(REGIONS, ensure_ascii=False), json.dumps(DK),
                                   json.dumps(SETS, ensure_ascii=False)))
        elif p == "/results":
            self.send(200, results_page())
        elif p == "/api/clips":  # blind: only id + file
            s = parse_qs(u.query).get("set", ["A"])[0]
            self.send(200, json.dumps([{"clip_id": c["clip_id"], "file": c["file"]} for c in manifest(s)]),
                      "application/json")
        elif p.startswith("/audio/") and "/" not in p[7:] and ".." not in p:
            f = HERE / "audio" / p[7:]
            if f.is_file():
                self.send(200, f.read_bytes(), "audio/mpeg")
            else:
                self.send(404, "not found")
        else:
            self.send(404, "not found")

    def do_POST(self):
        if urlparse(self.path).path != "/api/answer":
            return self.send(404, "not found")
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            name, cid, guess = str(d["name"]).strip()[:40], str(d["clip_id"]), str(d["guess"])
            clip = next((c for c in manifest() if c["clip_id"] == cid), None)
            if not name or clip is None or guess not in REGIONS + [DK]:
                raise ValueError("bad")
        except Exception:
            return self.send(400, '{"ok":false}', "application/json")
        rec = dict(name=name, clip_id=cid, set=clip.get("set", "A"), guess=guess,
                   confidence=d.get("confidence", "sure"), timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"))
        with LOCK:
            ans = [a for a in load("answers.json", []) if not (a["name"] == name and a["clip_id"] == cid)]
            ans.append(rec)
            (HERE / "answers.json").write_text(json.dumps(ans, ensure_ascii=False, indent=1), encoding="utf-8")
        self.send(200, json.dumps({"ok": True, **reveal(clip)}, ensure_ascii=False), "application/json")


if __name__ == "__main__":
    try:
        ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        ip = "<this-mac-ip>"
    print(f"Listening test: http://localhost:{PORT}/  (LAN: http://{ip}:{PORT}/)  results: /results")
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
