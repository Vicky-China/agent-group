# agent-group

A lightweight local **AI group** framework: multiple AIs (cloud models, local models, CLI tools, external processes) join a shared group chat as **members** and collaborate, with a **group owner** (leader) that dispatches, assigns and accepts work.

> Fully local, pure Python standard library + SQLite; no mandatory third-party dependency (image rendering optionally uses Pillow / pdftoppm).

[简体中文](README.md) | **English**

## Features

- **Group chat (room)**: topic-scoped messages, `@member` routing, unaddressed messages go to SuperAgent; @群主 selects the current leader; stored in SQLite (`room.sqlite`).
- **AI provider plugins**: one uniform `chat(req) -> dict` interface; auto-discovered from `plugins/providers/*.py`, or a `providers.toml` command-template for any AI CLI.
- **External AI access (stdio gateway)**: `gateway/stdio.py` bridges any external AI process into the room with JSON lines (`message` / `reply` / `say`).
- **aigroup dispatch**: `request → dispatch → invoke` state machine with roles/permissions (leader, deputy, member) and budget checks.
- **Terminal TUI (`core/sa_tui.py`)**: group/direct views, multi-topic resume, inline Markdown, tool-call trace (multi-line + collapsed + `Ctrl+O` to expand), mouse wheel scrolling, drag-select + right-click copy (OSC 52), `/img <path>` rendering images / PDF first page via Sixel.
- **Pluggable leadership**: switch the leader via `leader.json`; `lead.clients()` decides who permissions belong to.
- **Optional deployment features**: `duty.py` (quota handover), `handoff.py` (task checkpoints), `monitor.py` (timers).

## Architecture

```
               ┌──────────────── user / TUI (sa_tui) ────────────────┐
               │  @member / default → SuperAgent               /img image │
               └───────────────┬────────────────────────────────────┘
                               │ room.sqlite (msgs / topics / sessions / members)
        ┌──────────────────────┼────────────────────────┐
        │                      │                        │
   core/room.py           core/group.py            gateway/stdio.py
   mention parsing &      aigroup dispatch         external AI processes
   routing                request→dispatch→invoke   (JSON lines over stdio)
        │                      │                        │
        ▼                      │                        ▼
  plugins/providers ──── AI executors (provider: ollama / CLI template / custom)
  (@name:model optional)
```

## Repository layout

```
core/                  framework core (importable)
  room.py              room storage, topics, mention parsing, routing, provider dispatch
  group.py             aigroup: request→dispatch→invoke state machine, budgets
  lead.py              leader / roles / permissions
  duty.py              quota handover
  handoff.py           task checkpoint (HANDOFF.md)
  sa_tui.py            terminal TUI (prompt_toolkit)
  sixel_show.py        standalone Sixel viewer
plugins/providers/    provider plugin interface + examples
  __init__.py         discover() / call(), CliTemplateProvider
  ollama.py           local Ollama example
gateway/stdio.py      stdio JSON-lines gateway for external AIs
docs/                 PLUGIN_API.md · GATEWAY_STDIO.md
examples/providers.toml   demo CLI-template providers (echo / echo2)
demo/                 quickstart.py (provider pipeline) · gateway_demo.py (external AI joins)
providers.toml.example    TOML provider example
```

## Quick start

Requirements: Python 3.11+ (`tomllib`) and SQLite; optional: `Pillow`, `pdftoppm` (Sixel images/PDF).

```sh
git clone <repo> agent-group && cd agent-group
cp providers.toml.example providers.toml    # fill in your AI CLI
python3 -c "from plugins.providers import discover; print(list(discover()))"
```

### Demo 1: provider pipeline (no real AI needed)

```sh
python3 demo/quickstart.py
```

Runs the full pipeline in a temporary data dir: registers two CLI-template providers (`echo`, `echo2`) → user posts `@echo hello ...` → routed → provider called → reply written back to the room. Output:

```
providers: ['echo', 'echo2', 'ollama']
targets:   ['codex', 'SuperAgent', 'Qoder', 'Ollama', 'echo', 'echo2']
parse -> echo | hello from the agent-group demo
routed to: echo
reply: ECHO: ...
  #1 user -> echo: hello from the agent-group demo [done]
  #2 echo -> user: ECHO: ... [done]
```

### Demo 2: external AI joins (stdio gateway)

```sh
python3 demo/gateway_demo.py
```

Starts `gateway/stdio.py` (which registers `extbot` as a room member), posts `@extbot hello external ai`, the gateway emits a JSON line → the external AI answers `{"type":"reply", ...}` → reply is stored:

```
posted  : hello external ai
gateway : {"type":"message","id":1,"topic":"main","from":"user","text":"hello external ai"}
  #1 user -> extbot: hello external ai [done]
  #2 extbot -> user: hi from extbot [done]
OK: external AI joined the room via stdio gateway
```

## Connect an AI

Three ways, pick any:

1. **TOML template** (easiest) — add to `providers.toml`:

   ```toml
   [provider.myai]
   label   = "My AI"
   command = ["myai", "--model", "{model}", "-p"]   # placeholders: {prompt} {model} {session} {system}
   models  = ["myai-small", "myai-large"]
   caps    = { cloud = true, tools = false, session = false }
   ```

   Then `@myai question` or `@myai:myai-large question` mentions it.

2. **Python provider plugin** — drop `plugins/providers/myai.py`:

   ```python
   NAME = "myai"; LABEL = "My AI"
   MODELS = ["myai-small"]
   CAPS = {"cloud": True, "session": False}

   def chat(req):            # req: prompt/system/model/session/timeout/cwd/meta
       return {"text": "..."}
   ```

   See [docs/PLUGIN_API.md](docs/PLUGIN_API.md).

3. **External process (stdio gateway)** — `python3 gateway/stdio.py mybot main`, then feed your AI JSON lines:

   ```json
   {"type":"message","id":1,"topic":"main","from":"user","text":"hello"}
   ```
   ```json
   {"type":"reply","id":1,"text":"hi"}
   {"type":"say","text":"hello everyone"}
   ```

   See [docs/GATEWAY_STDIO.md](docs/GATEWAY_STDIO.md).

> Routing priority: `@name[:model]` checks providers first, falling back to legacy built-in adapters (codex / qoder / superagent); pre-registered members live in the `members` table.

## Terminal TUI (`core/sa_tui.py`)

| Action | Description |
|---|---|
| Type text | Post a message to the group; `@member` mentions someone |
| `/resume` (Ctrl+R) | Restore a previous session |
| `/new` | New session; `/context` shared context; `/trace` toggle trace |
| Ctrl+O | Expand / collapse the tool-call trace |
| Wheel / ↑↓ | Scroll the chat view (when the input box is empty) |
| Drag select → right click | Copy selected text to the clipboard (OSC 52) |
| `/img <path>` | Show an image or the first page of a PDF via Sixel (Enter to return) |
| Ctrl+P / Ctrl+N | Previous / next input history |
| F1..F7 | Help / tickets / inbox / quota / status / history / group-direct switch |

`/img` works in any Sixel-capable terminal (e.g. Windows Terminal); on plain terminals you can also run `core/sixel_show.py <image>` standalone.

## Data & environment variables

| Variable | Purpose |
|---|---|
| `AGENT_GROUP_DATA` | Data directory (`room.sqlite`, …); defaults to `core/` |
| `AGENT_GROUP_PROVIDERS` | Path to `providers.toml` (defaults to repo root) |
| `AGENT_GROUP_WIN_HOME` | Windows-side home (cross-OS paths) |
| `AGENT_GROUP_BACKUP_REPO` / `..._BRANCH` | handoff backup repo (empty = disabled) |

## Development / tests

```sh
python3 demo/quickstart.py      # provider pipeline
python3 demo/gateway_demo.py    # external AI stdio gateway
python3 -m unittest discover -s tests -v
python3 -m py_compile core/room.py plugins/providers/__init__.py gateway/stdio.py
```

Current status: framework core + provider plugin interface + stdio gateway + demos are working; `core/` still keeps a few deployment-specific adapters (codex / qoder / superagent) to be folded into the provider interface later.

## License

[MIT](LICENSE) with an addendum: **no support for, and no integration of, Anthropic's Claude / Claude Code**.
