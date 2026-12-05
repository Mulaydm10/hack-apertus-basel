"""EXP-S008 prep: channel augmentation of the ASGDTS training clips, so the dialect classifier cannot use mic/room.
Each selected clip (dialect_train.select_clips(12)) gets 3 random channel variants, 16 kHz mono WAV in
data_ext/asgdts_aug/<variant>/<clip>.wav. Variants drawn per clip (seeded): phone band + mu-law, low-bitrate MP3,
room echo, pink noise at 10-20 dB SNR, gain +-6 dB. Never applied to the official recordings."""
import random, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
SPEECH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SPEECH / "eval")); sys.path.insert(0, str(SPEECH / "src"))
from dialect_train import ASG, select_clips  # noqa: E402
OUT = SPEECH / "data_ext/asgdts_aug"
CHAIN = {
    "phone": "highpass=f=300,lowpass=f=3400,aresample=8000,aresample=16000",
    "mp3": None,  # handled by an encode/decode round trip at 24 kbit/s
    "echo": "aecho=0.8:0.7:{d}:0.35",
    "noise": None,  # amix with pink noise
    "gain": "volume={g}dB",
}
def run(c, k, rnd):
    src = ASG / "clips" / c["path"]
    v = rnd.choice(list(CHAIN)); dst = OUT / f"{k}" / (Path(c["path"]).stem + ".wav"); dst.parent.mkdir(parents=True, exist_ok=True)
    base = ["ffmpeg", "-v", "error", "-y", "-i", str(src)]
    if v == "mp3":
        mp3 = subprocess.run(base + ["-ac", "1", "-ar", "16000", "-b:a", "24k", "-f", "mp3", "-"], capture_output=True, check=True).stdout
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "-", "-ac", "1", "-ar", "16000", str(dst)], input=mp3, check=True)
    elif v == "noise":
        snr = rnd.uniform(10, 20)
        fc = (f"[0:a]aformat=sample_rates=16000:channel_layouts=mono,loudnorm=I=-23[s];"
              f"anoisesrc=color=pink:sample_rate=16000:amplitude=1,aformat=channel_layouts=mono,loudnorm=I={-23 - snr:.1f}[n];"
              "[s][n]amix=inputs=2:duration=first:normalize=0")
        subprocess.run(base + ["-filter_complex", fc, "-ac", "1", "-ar", "16000", str(dst)], check=True)
    else:
        af = CHAIN[v].format(d=rnd.randint(20, 90), g=rnd.choice([-6, -3, 3, 6]))
        subprocess.run(base + ["-af", af, "-ac", "1", "-ar", "16000", str(dst)], check=True)
    return v
if __name__ == "__main__":
    clips = select_clips(12); jobs = []
    for i, c in enumerate(clips):
        for k in range(3):
            jobs.append((c, k, random.Random(hash((c["path"], k)) & 0xFFFFFFFF)))
    with ThreadPoolExecutor(6) as ex:
        used = list(ex.map(lambda j: run(*j), jobs))
    from collections import Counter
    print(len(jobs), "augmented clips", Counter(used))
