"""Builds deck.html and ../TeamNoIdea_PitchDeck.pdf (10 slides, 16:9).  Run: python3 submissions/deck/make_deck.py"""
import sys
from pathlib import Path
D = Path(__file__).resolve().parent
sys.path.insert(0, str(D.parent))
import theme as t
CSS = t.BASE + """@page{size:1280px 720px;margin:0}*{margin:0;padding:0}
section{width:1280px;height:720px;padding:50px 68px;position:relative;overflow:hidden;background:var(--paper);break-after:page}
section:last-child{break-after:auto}.k{font-size:13px;margin-bottom:14px}
h1{font:italic 400 112px/1 'Instrument Serif',serif}h2{font:italic 400 48px/1.06 'Instrument Serif',serif;margin-bottom:26px;max-width:1130px}
p,li{font-size:20px;line-height:1.42}ul{list-style:none}li{padding-left:22px;position:relative;margin-bottom:11px}li:before{content:"●";position:absolute;left:0;color:var(--clay);font-size:11px;top:2px}
.row{display:flex;gap:20px}.c{flex:1;background:var(--card);border:1px solid var(--line);border-radius:18px;padding:20px 24px}
.c h3{font:600 21px Geist,sans-serif;margin-bottom:9px}.c p{font-size:17.5px;color:var(--soft)}.big{font:600 46px/1.15 'Geist Mono',monospace;color:var(--clay);letter-spacing:-.04em;margin-bottom:6px;white-space:nowrap}
.dark{background:var(--teal);color:#f4f0e8}.dark .k{color:#e8a58a}.dark a{color:#f4f0e8}
.n{position:absolute;right:34px;bottom:22px;font:13px 'Geist Mono',monospace;color:var(--muted)}.foot{position:absolute;left:68px;bottom:22px;font-size:13px;color:var(--muted);max-width:1060px}
table{border-collapse:collapse;width:100%}td,th{font-size:18px;text-align:left;padding:11px 14px;border-bottom:1px solid var(--line);vertical-align:top}th{font:500 12px 'Geist Mono',monospace;text-transform:uppercase;letter-spacing:.1em;color:var(--clay)}
.dark td{border-color:#2b5660}.dark td b{color:#e8a58a}
.q{border-radius:18px;padding:13px 18px;font-size:18px;line-height:1.36;margin-bottom:10px;max-width:640px}.u{background:var(--teal);color:#f4f0e8;margin-left:auto}.b{background:var(--card);border:1px solid var(--line)}
.tag{display:inline-block;font:500 11px 'Geist Mono',monospace;letter-spacing:.1em;color:var(--clay);margin-bottom:5px}
.warn{background:#f6ead5;border:1px solid var(--ochre);border-radius:18px;padding:14px 22px;margin-top:18px}.warn p{font-size:16.5px}
.ph{width:208px;height:430px;border-radius:24px}.bar span{font-size:17px}
figcaption{font:11px 'Geist Mono',monospace;color:var(--muted);margin-top:8px;text-align:center}"""
def img(n, style, cls="shot"): return f'<img class="{cls}" src="{(t.SHOTS / n).as_uri()}" style="{style}">'
S = []
def slide(html, cls=""): S.append(f'<section class="{cls}">{html}<div class="n">{len(S)+1}</div></section>')

slide('''<div style="position:absolute;left:68px;top:150px;width:700px"><div class="k">Grüezi · Hack Apertus Basel · CSS challenge</div>
<h1>Grüezi, CSS.</h1><p style="font-size:30px;line-height:1.35;margin-top:22px">A Swiss German voice assistant that explains health-insurance costs, <b>with sources</b>, on Apertus.</p>
<p style="margin-top:46px;font-family:Geist Mono,monospace;font-size:16px">Team No Idea · Dhruv</p><p style="color:#e8a58a;margin-top:6px">hack-apertus-basel.vercel.app/phone</p></div>
''' + img("answer.jpg", "position:absolute;right:100px;top:36px;width:300px;height:648px;border-radius:34px"), "dark")

slide('''<div class="k">The problem</div><h2>Many people learn how Franchise and Selbstbehalt work only when the first bill arrives.</h2>
<div class="row" style="margin-top:20px"><div class="c"><h3>The words are unfamiliar</h3><p>Franchise, Selbstbehalt, annual cap. Customers, especially young ones, may not know what to ask.</p></div>
<div class="c"><h3>People ask in dialect</h3><p>In everyday Swiss German or French, often with incomplete information.</p></div>
<div class="c"><h3>A wrong answer costs trust</h3><p>It must be sourced, calculated correctly, never a recommendation, never invented.</p></div></div>
<p style="font-size:30px;margin-top:70px;max-width:1000px">Our hypothesis: a spoken, step-by-step explanation of <i>your own</i> example helps more than static pages.</p>''' +
'<div class="foot">Problem framing from the CSS challenge description, which calls this a hypothesis to validate. We have not yet validated it with customers.</div>')

slide('''<div class="k">The solution</div><h2>Ask in your dialect. Get an answer you can check, and the next step.</h2>
<div class="row"><div style="width:460px;display:grid;gap:12px;align-content:start"><div class="c"><h3>Talk to it</h3><p>Phone web app, browser call or real phone line. Chrome extension guides css.ch forms.</p></div>
<div class="c"><h3>Dialect and language</h3><p>Züri-, Bärn-, Luzärn-, Baseldytsch and Standard German voices. Understands French, Italian, English.</p></div>
<div class="c"><h3>Tasks and handover</h3><p>Franchise change, move, accident and more; never asks for identifiers, never submits. Advisor gets a summary.</p></div></div>
<div class="row" style="flex:1;justify-content:flex-end;gap:18px">''' + "".join(f'<figure>{img(n, "", "shot ph")}<figcaption>{c}</figcaption></figure>' for n, c in
    [("home_app.jpg", "app · demo customer"), ("answer.jpg", "live answer · 5 Dec"), ("dialect.jpg", "dialects · list expanded")]) +
'''</div></div><div class="foot">Luzern and Basel voices not yet native-checked. No French voice on the phone line.</div>''')

slide('''<div class="k">One call, four behaviours</div><h2>Calculate, ask back, decline to choose, hand over.</h2>
<div class="row"><div style="flex:1.15"><div class="q u">«Meine Franchise ist 300 Franken, die Rechnung 1000. Wie viel muss ich zahlen?»</div>
<div class="q b"><span class="tag">CALCULATE · code</span><br>You pay <b>CHF 370</b> (300 Franchise + 70 Selbstbehalt), the insurer <b>CHF 630</b>. Assumptions shown.</div>
<div class="q u">«Ich habe eine Rechnung bekommen, wie viel muss ich selber zahlen?»</div>
<div class="q b"><span class="tag">CLARIFY</span><br>Asks for amount, Franchise and what is already paid, or offers a general example.</div></div>
<div style="flex:1"><div class="q u">«Welche Franchise soll ich wählen?»</div>
<div class="q b"><span class="tag">NO RECOMMENDATION</span><br>Gives the factors, points to priminfo.ch or an advisor. The choice stays yours.</div>
<div class="q u">«Können Sie meine letzte Behandlung nachschauen?»</div>
<div class="q b"><span class="tag">HANDOVER</span><br>No access to personal bills; asks not to share numbers; prepares a handover.</div></div></div>''' +
'<div class="foot">Questions shown as Standard German text, as our speech recogniser writes them; answers summarised in English (checked against the agent, 5 Dec). Typed dialect spellings are less reliable. Emergencies go to 144 first.</div>')

slide('<div class="k">Architecture</div><h2 style="margin-bottom:16px">Apertus understands and words. Code decides.</h2><div style="width:1100px;margin:0 auto">' + t.arch() + '</div>')

slide('''<div class="k">Meaningful use of Apertus</div><h2>The only language model at runtime, and it is kept honest.</h2>
<div class="row"><div class="c" style="width:560px;flex:none"><ul><li><b>70B</b>: drafts cited answers, criticises them, routes tasks, extracts values, rewrites into dialect</li>
<li><b>8B</b>: picks source pages, copies the evidence passage, guides forms</li>
<li><b>Evidence gate</b>: a sentence survives only if code finds its passage in BAG / css.ch text</li>
<li><b>Number checks</b>: invented digits are rejected; money comes from the calculator</li></ul></div>
<div style="flex:1">''' + img("know.jpg", "width:100%;height:400px;border-radius:18px;object-position:center") +
'''<figcaption>live knowledge graph · 454 BAG + css.ch pages</figcaption></div></div>
<div class="foot">Apertus v1.5, Apache-2.0. No fine-tuning.</div>''')

slide('''<div class="k">Evidence</div><h2>Measured on speech, questions, tasks and privacy.</h2>
<div class="c" style="margin-bottom:18px"><p style="margin-bottom:12px">10 BAG questions (internal set, 4 Dec): all required facts present. Expected source cited 10/10 vs 0/10; median time 11.7 s vs 3.5 s.</p>''' + t.bars(t.BAG) + '''</div>
<div class="row" style="margin-bottom:18px"><div class="c"><div class="big">10/10</div><p>official recordings: intent and numbers right (WER 0.157)</p></div>
<div class="c"><div class="big">58/60</div><p>voice turns across clean, phone band, noise, slow, fast; 7/7 dialect calls</p></div>
<div class="c"><div class="big">13–14/15</div><p>held-out questions, 3 sets, latest runs. Blind first runs: 13, 8, 12</p></div></div>
<div class="row"><div class="c"><div class="big">9/10 · 9/10</div><p>hard multi-turn · out-of-bounds</p></div>
<div class="c"><div class="big">34/40 · 30/39</div><p>self-service tasks with simulated callers; second set harder</p></div>
<div class="c"><div class="big">0</div><p>personal-data leaks in those 79 conversations</p></div></div>
<div class="foot">Team-run tests, partly on data used for tuning; later held-out runs are no longer blind. Results vary between runs. Native Bernese phone caller (5 Dec): ~75 % understood, dialect 80 % convincing; his fixes (slower voice, dates as words, no "2500" loop, presence and why-questions) went live the same day.</div>''')

slide('''<div class="k">Sovereign deployability and safety</div><h2>Open weights end to end. Target: Swiss sovereign cloud or on-premise.</h2>
<table><tr><th>Part</th><th>Demo today</th><th>Target</th></tr>
<tr><td><b>Apertus 70B / 8B</b></td><td>Swiss-hosted Keera gateway</td><td>Phoeniqs / CSCS or own GPUs</td></tr>
<tr><td><b>Speech</b>: Flix Whisper (Apache-2.0), Piper voices</td><td>team Mac</td><td>GPU host in Switzerland</td></tr>
<tr><td><b>Web app, session memory</b></td><td>Vercel + Upstash Redis</td><td>same FastAPI app and Redis on a Swiss host</td></tr>
<tr><td><b>Telephony</b></td><td>Vonage (carries audio only)</td><td>insurer's own telephony</td></tr></table>
<div class="row" style="margin-top:22px"><div class="c"><p><b>Safety in code:</b> 144 on emergencies · no recommendation or medical advice · identifiers refused and redacted · customer submits every form · human handover</p></div></div>
<div class="warn"><p><b>Gaps before real use:</b> browser speech recognition / voices in the app and extension may use the browser vendor's cloud; SwissDial voices are non-commercial (CC-BY-NC-4.0); css.ch content needs CSS consent.</p></div>''')

slide('''<div class="k">Value, cost, scale, feasibility</div><h2>Built to be run by an insurer, with the open points named.</h2>
<div class="row"><div class="c"><h3>Value (to validate)</h3><ul><li>First bill understood, with source</li><li>Forms prepared, fewer dead ends</li><li>Advisor gets a summary</li></ul></div>
<div class="c"><h3>Cost and scale</h3><ul><li>Emergencies, refusals and sums are decided in code</li><li>Demo speech runs on one consumer Mac</li><li>Stateless web tier; speech and model scale separately</li><li>Cost per call: not yet measured</li></ul></div>
<div class="c"><h3>Honest limits</h3><ul><li>Researched answers take about 6–15 s, phone more</li><li>Bern detection misses callers; dialect can be picked</li><li>Typed dialect is less reliable than speech</li><li>Dialect output sometimes mixes forms</li><li>Speech needs the team Mac online</li></ul></div></div>
<p style="margin-top:34px">Fits myCSS as a chat widget (design only): one JSON call returns answer, sources, calculation and handover.</p>''')

slide('''<div class="k">Next four weeks</div><h2>From hackathon prototype to a pilot CSS could test.</h2>
<table><tr><td><b>Faster</b></td><td>Streaming speech in and out, fewer sequential model calls. Goal: under 3 s (not yet shown)</td></tr>
<tr><td><b>Sovereign</b></td><td>Swiss GPU host, no browser speech services, commercially usable voices</td></tr>
<tr><td><b>Better dialect</b></td><td>Native-speaker review, more consented test callers, French and Italian voices</td></tr>
<tr><td><b>With CSS</b></td><td>Consented hand-off into customer systems and myCSS</td></tr></table>
<p class="serif" style="font-size:48px;margin-top:42px">Try it: <a href="https://hack-apertus-basel.vercel.app/phone">hack-apertus-basel.vercel.app/phone</a></p><p style="margin-top:12px;font-size:24px">Demo video: <a href="https://youtu.be/3BGeTppFWb0">youtu.be/3BGeTppFWb0</a></p>
<p style="margin-top:10px;color:#e8a58a">/site presentation · /call voice · /calls transcripts · github.com/Mulaydm10/hack-apertus-basel</p>''', "dark")

assert len(S) <= 10
html = f'<!doctype html><html lang="en"><meta charset="utf-8"><title>Team No Idea: pitch deck</title>{t.FONTS}<style>{CSS}</style><body>{"".join(S)}</body></html>'
(D / "deck.html").write_text(html.replace(t.SHOTS.as_uri(), "shots"))
t.pdf(html, D.parent / "TeamNoIdea_PitchDeck.pdf")
