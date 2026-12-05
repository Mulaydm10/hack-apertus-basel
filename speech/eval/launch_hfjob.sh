#!/usr/bin/env bash
# EXP-S008: launch the dialect-embedding job on Hugging Face (A10G, $1/h, hard 2 h cap = max $2).
# Run from anywhere:  bash ~/Dhruv/hack-apertus-basel/speech/eval/launch_hfjob.sh
set -euo pipefail
cd "$(dirname "$0")/.."
../.venv/bin/hf jobs uv run --flavor a10g-small --timeout 2h --secrets HF_TOKEN --name dialect-embed-s008 -v ./data_ext/hfjob_inputs:/inputs -d eval/hfjob_dialect_embed.py Mulaydm10/swiss-dialect-id-emb
