# agent-group

一个轻量的本机「AI 群」框架：多个 AI（云端模型 / 本地模型 / CLI 工具）像群成员一样在一个群聊里协作，由一个“群主”负责调度、派单和验收。

## 组成

| 目录 | 内容 |
|---|---|
| `core/` | 群聊 `room.py`（消息/会话/路由）、`group.py`（aigroup：request→dispatch→invoke）、`duty.py`（代管）、`lead.py`（群主）、`handoff.py`（任务断点）、`sa_tui.py`（终端 TUI）、`sixel_show.py` |
| `plugins/providers/` | AI Provider 插件接口 + 示例（`ollama.py`） |
| `gateway/` | `stdio.py`：外部 AI 进程用 JSON lines 接入群聊 |
| `docs/` | [插件接口](docs/PLUGIN_API.md)、[stdio 网关](docs/GATEWAY_STDIO.md) |
| `providers.toml.example` | 配置式接入任意 CLI 型 AI |

## 快速开始

```sh
git clone <this repo> agent-group && cd agent-group
cp providers.toml.example providers.toml   # 填你的 AI CLI
python3 -c "from plugins.providers import discover; print(list(discover()))"
```

## 演示（无需任何真实 AI）

`demo/quickstart.py` 用临时数据目录跑一遍完整链路：注册两个 CLI 模板
provider（echo / echo2）→ 用户发一条 `@echo ...` → 路由到该成员 →
调用 provider → 回复写回群聊：

```sh
python3 demo/quickstart.py
```

输出示例：

```
providers: ['echo', 'echo2', 'ollama']
targets:   ['codex', 'SuperAgent', 'Qoder', 'Ollama', 'echo', 'echo2']
parse -> echo | hello from the agent-group demo
routed to: echo
reply: ECHO: ...
  #1 user -> echo: hello from the agent-group demo [done]
  #2 echo -> user: ECHO: ... [done]
```

外部 AI 接入演示（不需要真实 AI，网关会先把 `extbot` 注册成群成员）：

```sh
python3 demo/gateway_demo.py
# posted  : hello external ai
# gateway : {"type":"message","id":1,"topic":"main","from":"user","text":"hello external ai"}
#   #1 user -> extbot: hello external ai [done]
#   #2 extbot -> user: hi from extbot [done]
# OK: external AI joined the room via stdio gateway
```

`core/room.py` 的 `respond()` 现在优先走 `plugins/providers` 的
provider（`@name` 或 `@name:model`），找不到才回落旧的内置适配器
（codex / qoder / superagent）。想接新 AI 只需在 `providers.toml`
加一个 `[provider.xxx]` 或在 `plugins/providers/` 放一个 `.py`。

接外部 AI 为群成员：

```sh
python3 gateway/stdio.py mybot main
```

然后给你的 AI 程序喂 JSON lines（协议见 docs/GATEWAY_STDIO.md）。

## Provider 插件

见 [docs/PLUGIN_API.md](docs/PLUGIN_API.md)。核心就一个函数：

```python
def chat(req) -> dict:   # req: prompt/system/model/session/timeout/cwd/meta
    ...                  # 返回 {"text": ..., "session": ..., "usage": {...}}
```

## 许可

MIT（见 `LICENSE`）。附加条款：不提供、不接受任何 Claude / Claude Code 接入。
