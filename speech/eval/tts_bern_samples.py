"""EXP-S026: Bern voice samples for listening checks -> demo/samples/*.wav + index.json (served at /samples).
Bern voice (SwissDial BE, Piper) on: everyday Bernese, hard Bernese, insurance answers with numbers, and the same
answer in Zürich voice / Standard German for comparison. Each sample is scored by our Bern detector (p_bern)."""
import asyncio, json, sys
from pathlib import Path
SP = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(SP / "src"))
import numpy as np, tts_bern, dialect_id
OUT = SP / "demo/samples"; OUT.mkdir(exist_ok=True)
S = [
 ("Alltag", "bern", "Grüessech mitenand, wie geit's Öich hütt?"),
 ("Alltag", "bern", "Mir hei gäng öppe viu z tüe, aber hütt isch es mau ruhig gsi."),
 ("Alltag", "bern", "Dr Gieu u ds Modi si mit em Velo uf Thun abe gfahre."),
 ("Alltag", "bern", "I ha d Miuch im Chäuer vergässe, äuä isch si jitz schlächt."),
 ("Alltag", "bern", "Am Samschtig gö mir uf e Märit go Chäs u Brot poschte."),
 ("Alltag", "bern", "Mir si am Sunntig uf e Gurte ufe gloffe, es isch wunderbar gsi."),
 ("Versicherung", "bern", "Momänt, i luege schnäu nache."),
 ("Versicherung", "bern", "Dir zalet zersch d Franchise vo 300 Franke, nachhär 10 % Selbstbehalt."),
 ("Versicherung", "bern", "Bi nere Rächnig vo 1190 Franke u ere Franchise vo 500 Franke zalet Dir im Ganze 569 Franke."),
 ("Versicherung", "bern", "Dr Selbstbehalt isch pro Jahr uf 700 Franke begränzt, für Ching under 18 uf 350 Franke."),
 ("Versicherung", "bern", "E bestimmti Franchise chan i Öich nid empfäle, das hanget vo Öiere Situation ab."),
 ("Versicherung", "bern", "Das chan i Öich leider nid säge. I verbinde Öich mit ere Mitarbeiterin."),
 ("Vergleich", "bern", "We aui Rächnige zalt sy, isch dä Fau erlediget u Dir müesst nüt meh mache."),
 ("Vergleich", "zh", "Wenn alli Rächnige zahlt sind, isch de Fall erlediget und Sie münd nüt meh mache."),
 ("Vergleich", "hd", "Wenn alle Rechnungen bezahlt sind, ist der Fall erledigt und Sie müssen nichts mehr tun."),
]
SPEEDS = {"bern": [1.0, 1.15, 1.3]}

async def main():
    z = np.load(dialect_id.BERN_HEAD)
    rows = []
    for i, (grp, v, text) in enumerate(S, 1):
        for sp in (SPEEDS.get(v, [1.15]) if i in (2, 8) else [1.15]):
            name = f"{i:02d}_{v}_{str(sp).replace('.', '')}.wav"
            wav = tts_bern.synth(tts_bern.voice_text(text, v), v, sp)
            (OUT / name).write_bytes(wav)
            p = None
            if v != "hd" or True:
                e = dialect_id.embed_wav(wav)
                lg = ((e - z["mu"]) / z["sd"]) @ z["W"] + z["b"]; p = round(float(np.exp(lg[1] - np.logaddexp(lg[0], lg[1]))), 3)
            rows.append({"file": name, "group": grp, "voice": v, "speed": sp, "text": text, "spoken": tts_bern.voice_text(text, v), "p_bern": p})
            print(f"{name:20s} p_bern={p:.3f}  {text[:70]}")
    (OUT / "index.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
asyncio.run(main())
