"""Example provider: local Ollama HTTP API (no cloud, no key)."""
import json
import urllib.request

NAME = "ollama"
LABEL = "Ollama"
CAPS = {"cloud": False, "tools": False, "session": False}
MODELS = ["qwen3:8b", "qwen3:14b"]


def available():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def chat(req):
    model = req.get("model") or MODELS[0]
    body = {
        "model": model,
        "prompt": req.get("prompt", ""),
        "stream": False,
        "options": {"num_predict": 800},
    }
    if req.get("system"):
        body["system"] = req["system"]
    rq = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(rq, timeout=req.get("timeout", 120)) as resp:
        data = json.load(resp)
    return {
        "text": data.get("response", "").strip(),
        "usage": {"tokens": data.get("eval_count")},
    }
