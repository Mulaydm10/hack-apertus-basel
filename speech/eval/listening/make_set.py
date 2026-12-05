"""Select 10 clips (4 official + 6 ASGDTS), convert to 16k mono mp3, write manifest.json."""
import csv, json, random, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # hack-apertus-basel
HERE = Path(__file__).resolve().parent
DATA = ROOT / "data"
AS = ROOT / "speech/data_ext/asgdts/Clickworker_Test_Set"
FFMPEG = "/opt/homebrew/bin/ffmpeg"
FFPROBE = "/opt/homebrew/bin/ffprobe"
REGION = {}
for cs, r in [("BS BL", "Basel"), ("BE FR SO", "Bern"), ("LU UR SZ OW NW ZG", "Innerschweiz"),
              ("ZH SH", "Zürich"), ("SG TG AR AI GL", "Ostschweiz"), ("VS", "Wallis")]:
    for c in cs.split():
        REGION[c] = r

OFFICIAL = [("02_basel_frage02.wav", "Basel"), ("05_bern_frage05.wav", "Bern"),
            ("07_wallis_frage07.wav", "Wallis"), ("09_innerschweiz_frage09.wav", "Innerschweiz")]
WANT = ["Basel", "Basel", "Bern", "Innerschweiz", "Zürich", "Ostschweiz"]


def dur(p):
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    return float(out)


rng = random.Random(42)
rows = list(csv.DictReader(open(AS / "all.tsv", encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
by_region = {}
for r in rows:
    reg = REGION.get(r["accent"].strip())
    if reg and reg != "Wallis":
        by_region.setdefault(reg, []).append(r)

picked, used = [], set()
for reg in WANT:
    cands = [r for r in by_region[reg] if r["client_id"] not in used]
    rng.shuffle(cands)
    choice = None
    for r in cands[:60]:
        d = dur(AS / "clips" / r["path"])
        if 4 <= d <= 8:
            choice = r
            break
    if choice is None:
        choice = cands[0]
    used.add(choice["client_id"])
    picked.append((reg, choice))

items = []
for f, reg in OFFICIAL:
    items.append(dict(source="official", original_path=str(DATA / f), true_region=reg,
                      speaker_id=f"official:{f[:2]}", sentence=""))
for reg, r in picked:
    items.append(dict(source="asgdts", original_path=str(AS / "clips" / r["path"]), true_region=reg,
                      speaker_id=r["client_id"], sentence=r["sentence"]))
rng.shuffle(items)

audio = HERE / "audio"
audio.mkdir(exist_ok=True)
manifest = []
for i, it in enumerate(items, 1):
    cid = f"clip{i:02d}"
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", it["original_path"], "-ar", "16000", "-ac", "1",
                    "-b:a", "48k", str(audio / f"{cid}.mp3")], check=True)
    manifest.append(dict(clip_id=cid, file=f"audio/{cid}.mp3", **it))

out = dict(clips=manifest, exclude_asgdts_speakers=[c["speaker_id"] for c in manifest if c["source"] == "asgdts"])
(HERE / "manifest.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
for c in manifest:
    print(c["clip_id"], c["true_region"], c["source"], c["speaker_id"], round(dur(audio / c["file"].split("/")[1]), 1), "s")
