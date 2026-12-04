"""Conversation state that survives serverless instances.

Upstash Redis (REST) when KV_REST_API_URL / KV_REST_API_TOKEN are set (Vercel adds them with the Upstash
integration); otherwise a plain in-process dict, so local runs and tests need nothing.
Values are JSON; every key expires after TTL seconds (a call is short, nothing personal is kept for long).
"""
from __future__ import annotations

import json
import os
import urllib.request

URL = os.environ.get("KV_REST_API_URL") or os.environ.get("UPSTASH_REDIS_REST_URL") or ""
TOKEN = os.environ.get("KV_REST_API_TOKEN") or os.environ.get("UPSTASH_REDIS_REST_TOKEN") or ""
TTL = int(os.environ.get("STORE_TTL", "21600"))  # 6 h
PREFIX = "vb:"
_MEM: dict[str, str] = {}


def remote() -> bool:
    return bool(URL and TOKEN)


def _cmd(*args):
    req = urllib.request.Request(URL.rstrip("/"), data=json.dumps([str(a) for a in args]).encode(),
                                 headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r).get("result")


def get(key: str, default=None):
    k = PREFIX + key
    try:
        raw = _cmd("GET", k) if remote() else _MEM.get(k)
    except Exception:
        raw = _MEM.get(k)  # store unreachable: keep the call going on this instance
    return json.loads(raw) if raw else default


def put(key: str, value) -> None:
    k, raw = PREFIX + key, json.dumps(value, ensure_ascii=False, default=list)
    _MEM[k] = raw
    if remote():
        try:
            _cmd("SET", k, raw, "EX", TTL)
        except Exception:
            pass


def append(key: str, item, limit: int = 300) -> None:
    """Small lists (handovers, messages, traces): newest first, capped."""
    cur = get(key, []) or []
    cur.insert(0, item)
    put(key, cur[:limit])
