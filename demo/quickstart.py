"""Offline headless example using only the public runtime."""
import os
from pathlib import Path
import sys
import tempfile

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / "core"))

with tempfile.TemporaryDirectory(prefix="agent-group-demo-") as data:
    os.environ["AGENT_GROUP_DATA"] = data
    os.environ["AGENT_GROUP_PROVIDERS"] = str(repo / "examples/providers.toml")
    from agent_group import Runtime

    with Runtime("echo") as app:
        app.report_quota("local")
        topic = app.new_topic("Demo")
        request = app.send("hello from the agent-group demo", topic=topic)
        print("reply:", app.wait(request))
