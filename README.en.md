# agent-group

[中文](README.md)

A headless Python 3.11+ framework for Linux and WSL. The calling model leads its own requests. The terminal UI, static leader, deputy, automatic takeover and delegated dispatch have been removed. SuperAgent remains a regular service adapter.

Run `python3 demo/quickstart.py` and `python3 demo/gateway_demo.py` for offline examples. Run `python3 -m unittest discover -s tests -v` for regression tests.

Add `core/` to the import path. Before importing, set `AGENT_GROUP_DATA` to a dedicated directory and `AGENT_GROUP_PROVIDERS` to [the example TOML](examples/providers.toml). Configuration is process-wide and imports set umask to 077.

```python
from agent_group import Runtime

with Runtime("echo") as app:
    app.report_quota("local")
    topic = app.new_topic("Demo")
    result = app.wait(app.send("hello", topic=topic))
    roster = app.roster()
```

Unaddressed messages and `@群主` target the caller. Explicit mentions change the recipient only. Each message retains the original caller. Recent public context and shared memory can reach cloud members.

Use one owner thread and one host per data directory. Use `Runtime(None)` for a host without a sender. Call `serve(stop_event)` or drive `tick()` every 0.8 seconds. Heartbeats expire after 9 seconds. A wait timeout leaves work in progress. Context exit joins active workers.

Launch MCP using `python3 core/group.py serve <member>` from a trusted host. Bind each identity separately. The process argument is a trust boundary, not authentication. A room host runs separately. Only the sender can approve or invoke a task. Cloud calls require explicit permission and DSH retains two-stage approval.

Report your own balance before participation via `report_quota`. Use `percent`, `credits`, `tokens` or `requests` with a nonnegative remaining value, or `unknown` or `local` without a value. Reports expire after 15 minutes. The roster shows the lowest fresh remaining percentage across active metered windows when applicable. Unknown balances are null. See the [gateway](docs/GATEWAY_STDIO.md) and [provider](docs/PLUGIN_API.md) protocols.

Ollama starts on demand when loopback refuses connections. Startup is serialized and the selected model is checked before inference. Set `AGENT_GROUP_OLLAMA_PORT` before import to use an isolated port instead of 11434. Check OLLAMA_MODELS if the service has an empty catalog. No model downloads or cloud fallback.

[License](LICENSE)
