"""Make 8-bit / 4-bit MLX copies of the converted Flix model (group size 64). Same model, smaller weights."""
import json, shutil, sys
from pathlib import Path
import mlx.core as mx, mlx.nn as nn
from mlx.utils import tree_flatten
from mlx_whisper.load_models import load_model
SPEECH = Path(__file__).resolve().parents[1]
SRC = SPEECH / "models/flix-large-v3-sg-mlx"
for bits in [int(b) for b in (sys.argv[1:] or ["8", "4"])]:
    dst = SPEECH / f"models/flix-large-v3-sg-mlx-q{bits}"; dst.mkdir(exist_ok=True)
    m = load_model(str(SRC), dtype=mx.float16)
    nn.quantize(m, group_size=64, bits=bits, class_predicate=lambda p, mod: isinstance(mod, (nn.Linear, nn.Embedding)) and mod.weight.shape[-1] % 64 == 0)
    mx.save_safetensors(str(dst / "weights.safetensors"), dict(tree_flatten(m.parameters())))
    cfg = json.loads((SRC / "config.json").read_text()); cfg["quantization"] = {"group_size": 64, "bits": bits}
    (dst / "config.json").write_text(json.dumps(cfg, indent=1)); print("wrote", dst.name)
