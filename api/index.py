"""Vercel entry point: the same FastAPI app as local uvicorn (src/voicebot/server.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from voicebot.server import app  # noqa: E402,F401
