"""Example provider: local Ollama HTTP API (no cloud, no key)."""
import json
import urllib.request
from pathlib import Path
import sys

if str(Path(__file__).resolve().parents[2] / "core") not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
import ollama_runtime as runtime

NAME = "ollama"
LABEL = "Ollama"
CAPS = {"cloud": False, "tools": False, "session": False}
MODELS = ["qwen3:8b", "qwen3:14b"]


def available():
    try:
        return bool(runtime.models())
    except Exception:
        return False


def chat(req):
    model = req.get("model") or MODELS[0]
    runtime.require_model(model)
    body = {
        "model": model,
        "prompt": req.get("prompt", ""),
        "stream": False,
        "options": {"num_predict": 800},
    }
    if req.get("system"):
        body["system"] = req["system"]
    rq = urllib.request.Request(
        runtime.base + "/api/generate",
        json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with runtime.http.open(rq, timeout=req.get("timeout", 120)) as resp:
        data = json.load(resp)
    return {
        "text": data.get("response", "").strip(),
        "usage": {"tokens": data.get("eval_count")},
    }
