"""Convert the Flix Swiss German Whisper (HF transformers format) to mlx-whisper format. Same weights, new runtime.

In : speech/models/flix-large-v3-sg  (config.json, model.safetensors)  — untouched
Out: speech/models/flix-large-v3-sg-mlx (config.json in OpenAI dims, weights.safetensors in fp16)
Usage: ../.venv/bin/python eval/convert_flix_mlx.py
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
from safetensors.numpy import load_file, save_file

SPEECH = Path(__file__).resolve().parents[1]
SRC = SPEECH / "models/flix-large-v3-sg"
DST = SPEECH / "models/flix-large-v3-sg-mlx"

# HF transformers Whisper -> OpenAI/mlx-whisper parameter names
RULES = [
    (r"^model\.", ""),
    (r"^encoder\.layers\.", "encoder.blocks."), (r"^decoder\.layers\.", "decoder.blocks."),
    (r"\.self_attn\.k_proj\.", ".attn.key."), (r"\.self_attn\.v_proj\.", ".attn.value."),
    (r"\.self_attn\.q_proj\.", ".attn.query."), (r"\.self_attn\.out_proj\.", ".attn.out."),
    (r"\.self_attn_layer_norm\.", ".attn_ln."),
    (r"\.encoder_attn\.k_proj\.", ".cross_attn.key."), (r"\.encoder_attn\.v_proj\.", ".cross_attn.value."),
    (r"\.encoder_attn\.q_proj\.", ".cross_attn.query."), (r"\.encoder_attn\.out_proj\.", ".cross_attn.out."),
    (r"\.encoder_attn_layer_norm\.", ".cross_attn_ln."),
    (r"\.fc1\.", ".mlp1."), (r"\.fc2\.", ".mlp2."), (r"\.final_layer_norm\.", ".mlp_ln."),
    (r"^encoder\.layer_norm\.", "encoder.ln_post."), (r"^decoder\.layer_norm\.", "decoder.ln."),
    (r"^encoder\.embed_positions\.weight$", "encoder.positional_embedding"),
    (r"^decoder\.embed_positions\.weight$", "decoder.positional_embedding"),
    (r"^decoder\.embed_tokens\.", "decoder.token_embedding."),
]


def rename(k: str) -> str:
    for a, b in RULES:
        k = re.sub(a, b, k)
    return k


def main():
    cfg = json.loads((SRC / "config.json").read_text())
    dims = {"n_mels": cfg["num_mel_bins"], "n_audio_ctx": cfg["max_source_positions"], "n_audio_state": cfg["d_model"],
            "n_audio_head": cfg["encoder_attention_heads"], "n_audio_layer": cfg["encoder_layers"],
            "n_vocab": cfg["vocab_size"], "n_text_ctx": cfg["max_target_positions"], "n_text_state": cfg["d_model"],
            "n_text_head": cfg["decoder_attention_heads"], "n_text_layer": cfg["decoder_layers"]}
    from safetensors.torch import load_file as load_torch
    import torch
    w = {k: t.to(torch.float16).numpy() for k, t in load_torch(str(SRC / "model.safetensors")).items()}
    out = {}
    for k, v in w.items():
        if k.startswith("proj_out"):  # tied to decoder.token_embedding
            continue
        nk = rename(k)
        if nk == "encoder.positional_embedding":  # fixed sinusoids, recomputed by mlx-whisper
            continue
        if re.match(r"^encoder\.conv[12]\.weight$", nk):
            v = np.transpose(v, (0, 2, 1))  # torch Conv1d (out, in, k) -> mlx (out, k, in)
        out[nk] = np.ascontiguousarray(v, dtype=np.float16)
    DST.mkdir(parents=True, exist_ok=True)
    save_file(out, str(DST / "weights.safetensors"))
    (DST / "config.json").write_text(json.dumps({**dims, "model_type": "whisper"}, indent=1))
    print(f"converted {len(out)} tensors -> {DST.relative_to(SPEECH)}  dims={dims}")
    leftover = [k for k in out if not re.match(r"^(encoder|decoder)\.", k)]
    if leftover:
        print("WARNING unmapped:", leftover[:10]); sys.exit(1)


if __name__ == "__main__":
    main()
