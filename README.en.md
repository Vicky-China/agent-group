# agent-group

[简体中文](README.md)

Connect local CLI tools, model APIs and external processes in a shared chat. SuperAgent routes messages and SQLite stores them by topic. Use `@member` to choose a recipient and `/leader` to select the group owner. **Unaddressed messages always go to SuperAgent**. Use `@群主` to address the current owner.

## Quick check

Use Python 3.11+ on Linux or Ubuntu under WSL. Both demos use the standard library and temporary directories. No keys, models or running services are required.

```sh
git clone https://github.com/Vicky-China/agent-group.git
cd agent-group
python3 demo/quickstart.py
python3 demo/gateway_demo.py
```

The first demo loads `echo` and `echo2` from the [example configuration](examples/providers.toml) and prints `reply: ECHO:`. The second registers `extbot` and exchanges JSON lines over stdio. Look for `OK: external AI joined the room via stdio gateway`.

## Start a local room

Run the commands from the repository root. Use the same data directory in both terminals. Keep the relay running in terminal one. Skip this step if a host already manages that directory.

```sh
export AGENT_GROUP_DATA="$HOME/.local/share/agent-group"
python3 core/superagent.py host
```

In terminal two, register the local `cat` command. It echoes its input, including the shared context.

```sh
export AGENT_GROUP_DATA="$HOME/.local/share/agent-group"
python3 core/superagent.py ai add demo-cat /usr/bin/cat
python3 core/superagent.py ai test demo-cat
python3 core/superagent.py group "@demo-cat hello"
python3 core/superagent.py messages
python3 core/superagent.py ai remove demo-cat
```

**Runtime requirements.** `host` supplies local queuing and member routing. Default SuperAgent replies, the main session and ticket management require a separately configured DSH SuperAgent user service, `superagent-web.service`, on local port 3091. The client uses the current service login URL. This repository does not install that service. Without DSH, explicitly address a configured member. Codex and Qoder require their signed-in CLIs. Ollama requires a running local server.

## Add an AI

If you have installed the launcher, substitute `superagent` for `python3 core/superagent.py`. Type `/ai` in the TUI to see members and commands. This example uses Ollama’s OpenAI-compatible API with `qwen3:8b` already installed.

```sh
python3 core/superagent.py ai list
python3 core/superagent.py ai api local http://127.0.0.1:11434/v1 qwen3:8b
python3 core/superagent.py ai test local
python3 core/superagent.py group "@local hello"
python3 core/superagent.py ai remove local
```

- `/ai add NAME EXECUTABLE [ARGS…]` registers a trusted local CLI. By default prompts go to stdin and replies come from stdout.
- `/ai api NAME URL MODEL [KEY_ENV_NAME]` uses Chat Completions. Remote endpoints require HTTPS. Supply the variable name, e.g. `MY_AI_KEY`. Both the test process and the running host must have access to it. Keep secrets out of commands, chat and the repository.
- `/ai test NAME` sends a short request that may incur charges. `/ai remove NAME` removes only members added this way and keeps their history.
- See [Python and TOML providers](docs/PLUGIN_API.md) and the [stdio gateway](docs/GATEWAY_STDIO.md). Select a model with `@member:model`, e.g. `@ollama:qwen3:8b`. Launch the gateway with `python3 core/superagent.py gateway extbot main` and connect the external process through pipes.

## Terminal and sessions

The full-screen UI requires `prompt_toolkit`. Install it in a virtual environment in terminal two. Optional image rendering requires Pillow and a Sixel terminal. PDF previews also require pdftoppm.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install prompt_toolkit
.venv/bin/python core/superagent.py
```

| Command | Action |
|---|---|
| `/new TITLE`, `/resume`, Ctrl+R | Create or resume a topic |
| `/context` | Preview shared messages for this topic |
| `/leader`, `/leader @codex`, `/leader reset` | Inspect, select or reset the global owner |
| `/inbox`, `/handoff`, `/duty` | Group requests, checkpoints and acting lead status |
| `/trace`, Ctrl+O | Toggle model and tool activity |
| `/img PATH`, F7 | Display an image or switch between room and main session |

Mentions select the responder. Prompts for built-ins and providers can include recent public messages in the same topic. These may leave the machine when you address a cloud member. The stdio gateway receives targeted messages according to its protocol. Keep sensitive data out of group chat.

## Configuration and tests

- `AGENT_GROUP_DATA` selects the data directory (default `core/`) for SQLite, owner settings and CLI-managed `ai.json`. Prefer a location outside the repository.
- `AGENT_GROUP_PROVIDERS` selects the TOML provider file, defaulting to `providers.toml` at the repository root. See the [configuration template](providers.toml.example).
- `AGENT_GROUP_WIN_HOME` sets the Windows home directory for cross-system metrics. Monitoring, automatic backups and scheduled failover require separate deployment. Cloning does not activate them.

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q core gateway plugins demo
```

## License

[LICENSE](LICENSE) contains the MIT terms and a No-Claude addendum.
