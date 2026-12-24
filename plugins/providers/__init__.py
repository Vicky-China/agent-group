"""Provider plugin interface for agent-group.

A provider is a Python module (or a TOML entry) that lets the framework talk
to one AI backend through a single uniform call::

    def chat(req) -> dict

req is a dict::

    {
      "prompt":  str,            # the message / task text
      "system":  str | None,     # optional system prompt
      "model":   str | None,     # model name from MODELS
      "session": str | None,     # opaque session id to resume (if CAPS["session"])
      "timeout": int,            # seconds
      "cwd":     str | None,     # working directory
      "meta":    dict,           # extra routing facts (topic, sender, ...)
    }

return dict::

    {
      "text":    str,            # required
      "session": str | None,     # optional, returned for later resume
      "usage":   {"tokens": int | None, "credits": float | None, ...},
    }

A module declares:

    NAME   = "myai"               # unique id, also the @mention name
    LABEL  = "My AI"              # optional display name
    CAPS   = {"cloud": False, "tools": False, "session": False}
    MODELS = ["model-a", ...]     # or models() -> list
    available() -> bool           # optional, default True

TOML providers (providers.toml at the repo root, or $AGENT_GROUP_PROVIDERS)::

    [provider.myai]
    label    = "My AI"
    command  = ["myai", "--model", "{model}", "-p"]  # prompt via stdin if {prompt} absent
    models   = ["model-a", "model-b"]
    caps     = { cloud = true, session = false }
    list_models = ["myai", "--list-models"]          # optional
"""
from __future__ import annotations

import importlib.util
import os
import pathlib
import subprocess
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent


class CliTemplateProvider:
    """Provider described by providers.toml (command template)."""

    def __init__(self, name: str, conf: dict):
        self.NAME = name
        self.LABEL = conf.get("label", name)
        self.CAPS = dict(conf.get("caps") or {})
        self._models = conf.get("models") or []
        self._cmd = list(conf.get("command") or [])
        self._list_models = conf.get("list_models")

    def models(self):
        if self._models:
            return list(self._models)
        if self._list_models:
            try:
                out = subprocess.check_output(self._list_models, text=True, timeout=30)
                return [x.strip() for x in out.splitlines() if x.strip()]
            except Exception:
                return []
        return []

    def available(self):
        exe = self._cmd[0] if self._cmd else ""
        return bool(exe) and (pathlib.Path(exe).exists() or bool(shutil_which(exe)))

    def chat(self, req):
        exe = pathlib.Path(self._cmd[0]).name.lower() if self._cmd else ""
        if exe in ("bash", "sh", "zsh", "dash", "fish", "pwsh", "powershell", "cmd", "cmd.exe", "env"):
            if any("{prompt}" in part for part in self._cmd):
                raise ValueError("command template puts {prompt} into a shell; pass the prompt via stdin instead")
        cmd = []
        has_prompt = False
        for part in self._cmd:
            if "{prompt}" in part:
                has_prompt = True
            cmd.append(
                part.replace("{prompt}", str(req.get("prompt", "")))
                .replace("{model}", str(req.get("model") or ""))
                .replace("{session}", str(req.get("session") or ""))
                .replace("{system}", str(req.get("system") or ""))
            )
        stdin = None if has_prompt else str(req.get("prompt", ""))
        p = subprocess.run(
            cmd,
            input=stdin,
            text=True,
            capture_output=True,
            timeout=req.get("timeout", 120),
            cwd=req.get("cwd"),
        )
        if p.returncode:
            raise RuntimeError((p.stderr or p.stdout or "provider failed").strip()[:500])
        return {"text": (p.stdout or "").strip()}


def shutil_which(name):
    from shutil import which
    return which(name)


class OpenAIChat:
    def __init__(self, name, conf):
        self.NAME = self.LABEL = name
        self.conf = conf
        self.MODELS = [conf["model"]]
        self.CAPS = {"cloud": True, "session": False}

    def available(self):
        return not self.conf["key"] or bool(os.getenv(self.conf["key"]))

    def chat(self, req):
        import json, urllib.request
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args):
                return None
        headers = {"Content-Type": "application/json"}
        if self.conf["key"]:
            headers["Authorization"] = "Bearer " + os.environ[self.conf["key"]]
        url = self.conf["url"]
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        messages = []
        if req.get("system"):
            messages.append({"role": "system", "content": str(req["system"])})
        messages.append({"role": "user", "content": req["prompt"]})
        body = dict(model=self.conf["model"], stream=False, messages=messages)
        if self.conf.get("max_tokens"):
            body["max_tokens"] = int(self.conf["max_tokens"])
        rq = urllib.request.Request(url, json.dumps(body).encode(), headers)
        with urllib.request.build_opener(NoRedirect).open(rq, timeout=req.get("timeout", 90)) as response:
            return {"text": json.load(response)["choices"][0]["message"]["content"]}




_CACHE = {"sig": None, "providers": None}


def _signature():
    parts = []
    for p in sorted(HERE.glob("*.py")):
        try:
            parts.append((p.name, p.stat().st_mtime_ns))
        except OSError:
            pass
    cfg = pathlib.Path(os.environ.get("AGENT_GROUP_PROVIDERS", str(ROOT / "providers.toml")))
    parts.append(("providers.toml", cfg.stat().st_mtime_ns if cfg.exists() else None))
    managed = pathlib.Path(os.environ.get("AGENT_GROUP_DATA", ROOT / "core")).expanduser() / "ai.json"
    parts.append(("ai.json", managed.stat().st_mtime_ns if managed.exists() else None))
    return tuple(parts)


def discover():
    """Return {name: provider-object/module} of all available providers."""
    sig = _signature()
    if _CACHE["providers"] is not None and _CACHE["sig"] == sig:
        return _CACHE["providers"]
    providers = {}
    for p in sorted(HERE.glob("*.py")):
        if p.name.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location("provider_" + p.stem, p)
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except Exception:
            continue
        if hasattr(mod, "NAME") and hasattr(mod, "chat"):
            providers[mod.NAME] = mod
    cfg = pathlib.Path(
        os.environ.get("AGENT_GROUP_PROVIDERS", str(ROOT / "providers.toml"))
    )
    if cfg.exists():
        try:
            data = tomllib.loads(cfg.read_text())
        except Exception:
            data = {}
        for name, conf in (data.get("provider") or {}).items():
            providers[name] = CliTemplateProvider(name, conf)
    managed = pathlib.Path(os.environ.get("AGENT_GROUP_DATA", ROOT / "core")).expanduser() / "ai.json"
    if managed.exists():
        import json
        for name, conf in json.loads(managed.read_text()).items():
            if name not in providers:
                cls = OpenAIChat if conf["kind"] == "API" else CliTemplateProvider
                providers[name] = cls(name, conf)
    _CACHE["sig"] = sig
    _CACHE["providers"] = providers
    return providers


def call(name, req):
    """Invoke one provider by name; raises KeyError if unknown."""
    providers = discover()
    if name not in providers:
        raise KeyError("unknown provider: " + name)
    return providers[name].chat(req)
