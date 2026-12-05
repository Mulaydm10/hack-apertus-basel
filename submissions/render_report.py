"""technical_report.md -> TeamNoIdea_Report.pdf.  Run: uv run --with markdown python submissions/render_report.py"""
import re
import markdown
import theme as t

css = t.BASE + """@page{size:A4;margin:15mm 15mm 16mm;background:#f4f0e8;@bottom-left{content:"CSS VOICE GUIDE · TEAM NO IDEA";font:7pt 'Geist Mono',monospace;letter-spacing:.12em;color:#857d70}@bottom-right{content:counter(page);font:8pt 'Geist Mono',monospace;color:#b5502b}}
body{font-size:8.9pt;line-height:1.4}.k{font-size:7.4pt}
h1{font:italic 400 29pt/1.02 'Instrument Serif',serif;margin:8px 0 7px}
h2{font:italic 400 15.5pt/1.1 'Instrument Serif',serif;margin:12px 0 5px;padding-top:6px;border-top:.8px solid var(--line);break-after:avoid}
h3{font:600 9.6pt Geist,sans-serif;color:var(--teal);margin:8px 0 3px;break-after:avoid}
p{margin:4px 0}ul,ol{margin:4px 0;padding-left:16px}li{margin:1.5px 0}li::marker{color:var(--clay)}
table{border-collapse:separate;border-spacing:0;width:100%;font-size:7.7pt;line-height:1.3;margin:6px 0;background:var(--card);border:.8px solid var(--line);border-radius:10px;overflow:hidden}
tr{break-inside:avoid}th,td{border-bottom:.8px solid var(--line);padding:3px 7px;text-align:left;vertical-align:top}tr:last-child td{border-bottom:0}
th{font:500 6.6pt 'Geist Mono',monospace;letter-spacing:.09em;text-transform:uppercase;color:var(--clay);padding:5px 7px}
code{font-family:'Geist Mono',monospace;font-size:.88em;overflow-wrap:anywhere}
pre{background:var(--teal);color:#f4f0e8;border-radius:10px;padding:8px 12px;font-size:7.2pt;white-space:pre-wrap;break-inside:avoid}
.card{background:var(--card);border:.8px solid var(--line);border-radius:13px;padding:9px 12px;break-inside:avoid;margin:7px 0}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:7px}.stats .card{margin:3px 0}
.big{font:600 19pt/1.1 'Geist Mono',monospace;color:var(--clay);letter-spacing:-.03em}.stats p{font-size:7.6pt;line-height:1.3;color:var(--soft);margin:3px 0 0}
.phones{display:flex;gap:14px;justify-content:center;break-inside:avoid;margin:8px 0}.phones figure{margin:0;width:44mm}
.phones .shot{width:44mm;height:85mm;border-radius:13px}figcaption{font:6.8pt/1.35 'Geist Mono',monospace;color:var(--muted);margin-top:4px}
.wide{margin:6px 0 0;break-inside:avoid}.map{height:50mm;border:.8px solid var(--line);border-radius:13px;background-size:cover;background-position:center}
.refs{break-inside:avoid}"""

def img(n, cls="shot"): return f'<img class="{cls}" src="{(t.SHOTS / n).as_uri()}">'

def fig(n, cap): return f"<figure>{img(n)}<figcaption>{cap}</figcaption></figure>"

body = markdown.markdown((t.ROOT / "technical_report.md").read_text(), extensions=["tables", "fenced_code"])
def put(pattern, new):
    global body
    body, n = re.subn(pattern, lambda m: new(m), body, count=1, flags=re.S)
    assert n == 1, pattern

stats = "".join(f'<div class="card"><div class="big">{v}</div><p>{l}</p></div>' for v, l in [
    ("10/10", "official speech set: intent and numbers (WER 0.157)"), ("9 vs 1", "BAG questions of 10 with all facts: system vs Apertus 70B alone"),
    ("58/60", "voice turns across phone band, noise, slow, fast"), ("0", "personal-data leaks in 79 simulated task conversations")])
put(r"<h1>", lambda m: '<div class="k">Hack Apertus Basel · CSS challenge · Technical report</div><h1>')
put(r"<p><strong>Headline results:.*?</p>", lambda m: f'<div class="stats">{stats}</div><p>Small test sets, partly used for tuning (section 8).</p>')
put(r'<p><img[^>]*architecture\.svg[^>]*></p>', lambda m: f'<div class="card">{t.arch()}</div>')
put(r"<h3>3\.1 One turn</h3>", lambda m: '<div class="phones">' + fig("home_app.jpg", "Phone app. Demo customer “Lea”; sample bill.") +
    fig("answer.jpg", "Live answer, 5 Dec: split computed in code, sources linked.") +
    fig("dialect.jpg", "Dialect picker (list expanded for the screenshot).") + "</div>" + m[0])
put(r"<p>In total the index holds.*?</p>", lambda m: m[0] + f'<div class="wide"><div class="map" style="background-image:url({(t.SHOTS / "know.jpg").as_uri()})"></div><figcaption>Live knowledge graph on /site: questions, concepts, verified facts, BAG and css.ch pages, tasks, rules.</figcaption></div>')
put(r"<p><strong>Test criteria:", lambda m: '<div class="card"><div class="k">BAG-10 · all required facts present</div><div style="margin-top:8px">' + t.bars(t.BAG) + "</div></div>" + m[0])
put(r"<h2>References</h2>.*$", lambda m: f'<div class="refs">{m[0]}</div>')
t.pdf(f'<!doctype html><html lang="en"><meta charset="utf-8"><base href="{t.ROOT.as_uri()}/"><title>Team No Idea: technical report</title>{t.FONTS}<style>{css}</style><body>{body}</body></html>',
      t.ROOT / "TeamNoIdea_Report.pdf")
