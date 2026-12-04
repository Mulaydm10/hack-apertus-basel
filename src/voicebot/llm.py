"""Minimal OpenAI-compatible chat client (standard library only). Not yet verified against the gateway."""

import json
import os
import urllib.request


def chat(messages: list[dict], temperature: float = 0.0, timeout: float = 60) -> str:
    missing = [k for k in ("LLM_NAME", "LLM_BASE_URL", "LLM_API_KEY") if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"missing environment variables: {', '.join(missing)}")
    body = {"model": os.environ["LLM_NAME"], "messages": messages, "temperature": temperature}
    request = urllib.request.Request(
        os.environ["LLM_BASE_URL"].rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {os.environ['LLM_API_KEY']}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)["choices"][0]["message"]["content"]
