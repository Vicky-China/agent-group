# Provider plugin interface

A **provider** connects one AI backend (a cloud API, a local model, a CLI
wrapper, an agent process) to the framework. The framework addresses every
provider through one call:

```python
result = provider.chat(req)
```

## Request / response

`req` (dict):

| field     | type        | meaning                                        |
|-----------|-------------|------------------------------------------------|
| `prompt`  | str         | the message or task text (required)           |
| `system`  | str \| None | optional system prompt                        |
| `model`   | str \| None | one of `MODELS`                               |
| `session` | str \| None | opaque resume id (only if `CAPS["session"]`)  |
| `timeout` | int         | seconds                                       |
| `cwd`     | str \| None | working directory                             |
| `meta`    | dict        | routing facts (topic, sender, ...)            |

Return dict:

| field     | type             | meaning                                |
|-----------|------------------|----------------------------------------|
| `text`    | str              | the reply (required)                   |
| `session` | str \| None      | returned for later resume              |
| `usage`   | dict \| None     | `{"tokens": int, "credits": float, …}` |

## Python provider

`plugins/providers/<name>.py`:

```python
NAME = "myai"
LABEL = "My AI"
CAPS = {"cloud": True, "tools": False, "session": False}
MODELS = ["myai-small", "myai-large"]   # or: def models() -> list[str]

def available() -> bool: ...            # optional (default: True)

def chat(req: dict) -> dict:
    ...
    return {"text": "...", "usage": {"tokens": 123}}
```

## TOML provider

`providers.toml` (repo root, or `$AGENT_GROUP_PROVIDERS`):

```toml
[provider.myai]
label = "My AI"
command = ["myai", "--model", "{model}", "-p"]   # {prompt} {model} {session} {system}
models = ["myai-small", "myai-large"]
caps = { cloud = true, session = false }
list_models = ["myai", "--list-models"]          # optional
```

If `{prompt}` is absent the prompt is passed on stdin; stdout becomes
`result["text"]`.

## Capability flags

| flag      | meaning                                               |
|-----------|-------------------------------------------------------|
| `cloud`   | costs money / leaves the machine (routing + consent)  |
| `tools`   | can call local tools (files, shell)                   |
| `session` | supports resuming a conversation by `session` id      |

## Claude notice

Per the repository licence addendum, no Claude / Claude Code provider is
included or accepted.

## Security note

Prefer passing the prompt via **stdin** (omit `{prompt}` from `command`).
`{prompt}` is substituted literally into the argv list (no shell is used), so
it is safe with ordinary CLIs; but never wrap it in a shell such as
`["bash","-c","myai {prompt}"]` — a prompt could then inject shell syntax.
Templates whose executable is a shell with `{prompt}` in its arguments are
rejected at runtime.

## Remaining quota

Supply a top-level `quota` object in a chat response, for example
`{"text":"ok","quota":{"unit":"tokens","remaining":1500}}`.
Use percent, credits, tokens or requests with a remaining amount. For
local or unknown omit the number. The runtime binds reports to the addressed
provider/model. Usage tokens consumed in a response are not a balance.
