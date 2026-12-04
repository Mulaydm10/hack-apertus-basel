"""Make harder copies of the 10 official recordings for stress tests (idea 7). Output: eval/augmented/<variant>/
(gitignored). Same filenames' first two digits, so eval/score.py --audio-dir eval/augmented/<variant> works.

Variants:
  phone8k   telephone band: 300-3400 Hz, 8 kHz mono, mu-law round trip (what a phone line delivers)
  noise     16 kHz + pink noise at ~10 dB SNR (busy room / street)
  slow      speed 0.9 (pitch kept)
  fast      speed 1.1 (pitch kept)
  phone_noise  phone band + noise together (worst case)
"""
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent.parent / "data"
OUT = HERE / "augmented"
PHONE = "highpass=f=300,lowpass=f=3400,aresample=8000"
NOISE = ("[0:a]aformat=sample_rates=16000:channel_layouts=mono,loudnorm=I=-23[s];"
         "anoisesrc=color=pink:sample_rate=16000:amplitude=1,aformat=channel_layouts=mono,loudnorm=I=-33[n];"
         "[s][n]amix=inputs=2:duration=first:normalize=0")
VARIANTS = {
    "phone8k": ["-af", PHONE, "-ac", "1", "-ar", "8000", "-c:a", "pcm_mulaw", "-f", "wav", "-"],
    "noise": ["-filter_complex", NOISE, "-ac", "1", "-ar", "16000"],
    "slow": ["-af", "atempo=0.9", "-ac", "1", "-ar", "16000"],
    "fast": ["-af", "atempo=1.1", "-ac", "1", "-ar", "16000"],
    "phone_noise": ["-filter_complex", NOISE + "," + PHONE, "-ac", "1", "-ar", "8000"],
}


def run(src: Path, variant: str, dst: Path):
    if variant == "phone8k":  # mu-law round trip, then store as plain 8 kHz PCM
        mulaw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), *VARIANTS[variant]],
                               capture_output=True, check=True).stdout
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "-", "-c:a", "pcm_s16le", str(dst)],
                       input=mulaw, check=True)
    else:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), *VARIANTS[variant], str(dst)], check=True)


if __name__ == "__main__":
    for v in VARIANTS:
        (OUT / v).mkdir(parents=True, exist_ok=True)
        for f in sorted(SRC.glob("[0-9][0-9]_*.wav")):
            run(f, v, OUT / v / f"{f.stem}__{v}.wav")
        print(v, len(list((OUT / v).glob("*.wav"))), "files")
