"""Vercel entry point: the same FastAPI app as local uvicorn (src/voicebot/server.py).

vercel.json rewrites every path to /api/index?__p=<original path>; this wrapper restores the original path
(and the caller's own query string) before FastAPI routes the request.
"""
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from voicebot.server import app as _app  # noqa: E402


async def app(scope, receive, send):
    if scope["type"] in ("http", "websocket"):
        q = parse_qsl(scope.get("query_string", b"").decode(), keep_blank_values=True)
        orig = next((v for k, v in q if k == "__p"), None)
        if orig is not None:
            path = "/" + orig.lstrip("/")
            rest = urlencode([(k, v) for k, v in q if k != "__p"])
            scope = {**scope, "path": path, "raw_path": path.encode(), "query_string": rest.encode()}
    await _app(scope, receive, send)
