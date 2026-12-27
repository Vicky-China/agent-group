"""Start the local Ollama backend only when an inference request needs it."""
import errno
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.error
import urllib.request

http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
port = int(os.environ.get("AGENT_GROUP_OLLAMA_PORT", "11434"))
if not 1 <= port <= 65535:
    raise ValueError("Invalid local Ollama port")
address = f"127.0.0.1:{port}"
base = "http://" + address


def models():
    try:
        with http.open(base + "/api/tags", timeout=3) as response:
            rows = json.load(response).get("models")
            if isinstance(rows, list):
                return {item["name"] for item in rows}
            raise RuntimeError("Invalid Ollama /api/tags response")
    except urllib.error.URLError as exc:
        if getattr(exc.reason, "errno", None) == errno.ECONNREFUSED:
            return None
        raise


def ready():
    return models() is not None


def require_model(model):
    ensure_running()
    installed = models()
    if not installed:
        raise ValueError("Ollama 服务没有可用模型，请检查服务的 OLLAMA_MODELS 目录。")
    if model not in installed and model + ":latest" not in installed:
        raise ValueError("Ollama 未安装指定模型 " + model)


def launch():
    exe = shutil.which("ollama")
    if exe:
        env = dict(os.environ, OLLAMA_HOST=address, OLLAMA_NO_CLOUD="1")
        return subprocess.Popen([exe, "serve"], env=env, start_new_session=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    ps = shutil.which("powershell.exe") or "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    script = r"""
$ErrorActionPreference = 'Stop'
$exe = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$models = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS','User')
if (-not $models) { $models = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS','Machine') }
if ($models) { $env:OLLAMA_MODELS = $models }
$env:OLLAMA_HOST = '__ADDRESS__'
$env:OLLAMA_NO_CLOUD = '1'
Start-Process -FilePath $exe -ArgumentList 'serve' -WindowStyle Hidden
"""
    if not Path(ps).is_file():
        raise ValueError("Ollama 未安装或不可执行。")
    subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", script.replace("__ADDRESS__", address)],
                   check=True, timeout=15)


def probe():
    try:
        return ready()
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, ConnectionResetError)):
            return None
        raise
    except (TimeoutError, ConnectionResetError):
        # A server that has bound its port may still be loading models.
        return None


def ensure_running():
    if probe():
        return
    folder = Path.home() / ".cache" / "agent-group"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "ollama.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = probe()
        if state:
            return
        proc = launch() if state is False else None
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if probe():
                return
            if proc and proc.poll() is not None:
                raise RuntimeError("ollama serve exited before becoming ready")
            time.sleep(0.3)
        raise TimeoutError("Ollama did not become ready on " + base)
