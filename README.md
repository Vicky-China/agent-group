# agent-group

简体中文 | [English](README.en.md)

一个轻量的本机「AI 群」框架：把多个 AI（云端模型、本地模型、CLI 工具、外部进程）当成**群成员**放进同一个群聊协作，由**群主**负责调度、派单与验收。

> 纯本机、纯 Python 标准库 + SQLite，无强制第三方依赖（图片渲染可选 Pillow / pdftoppm）。

## 特性

- **群聊（room）**：话题（topic）隔离的群消息，`@成员` 点名路由，未点名默认 SuperAgent 回复，@群主 跟随当前设置；消息落 SQLite（`room.sqlite`）。
- **AI 接入（provider 插件）**：统一一个 `chat(req) -> dict` 接口；`plugins/providers/*.py` 自动发现，或 `providers.toml` 用命令行模板接入任意 AI CLI。
- **外部 AI 接入（stdio 网关）**：`gateway/stdio.py` 用 JSON lines 把任意外部 AI 进程接进群聊（`message` / `reply` / `say`）。
- **aigroup 调度**：`request → dispatch → invoke` 状态机，角色/权限（群主、副群主、成员）与预算校验。
- **终端 TUI（`core/sa_tui.py`）**：群聊/单聊、多话题恢复、消息行内 Markdown、工具调用过程 trace（多行 + 折叠 + `Ctrl+O` 展开）、鼠标滚轮滚动、拖选高亮 + 右键复制（OSC 52）、`/img 路径` 用 Sixel 真图显示图片/PDF 首页。
- **可插拔的群主/权限**：`leader.json` 切群主；`lead.clients()` 决定权限归属。
- **可选的部署能力**：`duty.py`（额度代管接管）、`handoff.py`（任务断点）、`monitor.py`（定时器）。

## 架构

```
               ┌──────────────── 用户 / TUI(sa_tui) ────────────────┐
               │   @成员 / 不点名 → SuperAgent              /img 图片   │
               └───────────────┬───────────────────────────────────┘
                               │ room.sqlite (msgs / topics / sessions / members)
        ┌──────────────────────┼───────────────────────┐
        │                      │                       │
   core/room.py           core/group.py            gateway/stdio.py
   点名解析 & 路由        aigroup 调度状态机         外部 AI 进程(JSON lines)
        │             request→dispatch→invoke             │
        ▼                      │                         ▼
  plugins/providers ──── 各 AI 执行者（provider：ollama / CLI 模板 / 自定义）
  （@name:model 可选）
```

## 目录结构

```
core/                 框架本体（可直接 import）
  room.py             群聊存储、话题、点名解析、路由、provider 分发
  group.py            aigroup：request→dispatch→invoke、状态机、预算
  lead.py             群主/角色/权限
  duty.py             代管（额度接管）
  handoff.py          任务断点（HANDOFF.md）
  sa_tui.py           终端 TUI（prompt_toolkit）
  sixel_show.py       Sixel 图片查看脚本
plugins/providers/    Provider 插件接口 + 示例
  __init__.py         discover() / call()，CliTemplateProvider
  ollama.py           本地 Ollama 示例
gateway/stdio.py      外部 AI 的 stdio JSON-lines 网关
docs/                 PLUGIN_API.md · GATEWAY_STDIO.md
examples/providers.toml   演示用 CLI 模板 provider（echo / echo2）
demo/                 quickstart.py（provider 链路）· gateway_demo.py（外部 AI 进群）
providers.toml.example    配置式接入示例
```

## 快速开始

要求：Python 3.11+（用到 `tomllib`）与 SQLite；可选：`Pillow`、`pdftoppm`（Sixel 图片/PDF）。

```sh
git clone <repo> agent-group && cd agent-group
cp providers.toml.example providers.toml    # 按需改，填你的 AI CLI
python3 -c "from plugins.providers import discover; print(list(discover()))"
```

### 演示 1：provider 链路（无需真实 AI）

```sh
python3 demo/quickstart.py
```

用临时数据目录跑完整链路：注册两个 CLI 模板 provider（`echo`、`echo2`）→ 用户发 `@echo hello ...` → 路由 → 调 provider → 回复写回群聊。输出类似：

```
providers: ['echo', 'echo2', 'ollama']
targets:   ['codex', 'SuperAgent', 'Qoder', 'Ollama', 'echo', 'echo2']
parse -> echo | hello from the agent-group demo
routed to: echo
reply: ECHO: ...
  #1 user -> echo: hello from the agent-group demo [done]
  #2 echo -> user: ECHO: ... [done]
```

### 演示 2：外部 AI 进群（stdio 网关）

```sh
python3 demo/gateway_demo.py
```

启动 `gateway/stdio.py`（自动把 `extbot` 注册为群成员），发 `@extbot hello external ai`，网关吐出 JSON line → 外部 AI 回 `{"type":"reply", ...}` → 回复落库：

```
posted  : hello external ai
gateway : {"type":"message","id":1,"topic":"main","from":"user","text":"hello external ai"}
  #1 user -> extbot: hello external ai [done]
  #2 extbot -> user: hi from extbot [done]
OK: external AI joined the room via stdio gateway
```

## 接入一个 AI

三种方式，任选：

1. **TOML 模板**（最省事）——在 `providers.toml` 加：

   ```toml
   [provider.myai]
   label   = "My AI"
   command = ["myai", "--model", "{model}", "-p"]   # 占位符 {prompt} {model} {session} {system}
   models  = ["myai-small", "myai-large"]
   caps    = { cloud = true, tools = false, session = false }
   ```

   之后 `@myai 问题`、`@myai:myai-large 问题` 即可点名。

2. **Python provider 插件**——放 `plugins/providers/myai.py`：

   ```python
   NAME = "myai"; LABEL = "My AI"
   MODELS = ["myai-small"]
   CAPS = {"cloud": True, "session": False}

   def chat(req):            # req: prompt/system/model/session/timeout/cwd/meta
       return {"text": "..."}
   ```

   详情见 [docs/PLUGIN_API.md](docs/PLUGIN_API.md)。

3. **外部进程（stdio 网关）**——`python3 gateway/stdio.py mybot main`，然后按 JSON lines 喂你的 AI：

   ```json
   {"type":"message","id":1,"topic":"main","from":"user","text":"hello"}
   ```
   ```json
   {"type":"reply","id":1,"text":"hi"}
   {"type":"say","text":"hello everyone"}
   ```

   详情见 [docs/GATEWAY_STDIO.md](docs/GATEWAY_STDIO.md)。

> 路由优先级：`@name[:model]` 先查 provider，找不到才回落旧的内置适配器（codex / qoder / superagent）；预注册成员见 `members` 表。

## 终端 TUI 用法（`core/sa_tui.py`）

| 操作 | 说明 |
|---|---|
| 直接输入 | 群聊里发消息；`@成员` 点名 |
| `/resume`（Ctrl+R） | 恢复历史会话（会话列表） |
| `/new` | 新建会话；`/context` 看共享前文；`/trace` 切 trace 显隐 |
| Ctrl+O | 展开/折叠工具调用过程（trace） |
| 滚轮 / ↑↓ | 滚动群聊画面（输入框为空时） |
| 鼠标拖选 → 右键 | 复制选中文本到剪贴板（OSC 52） |
| `/img <路径>` | 用 Sixel 在终端显示图片或 PDF 第一页（按 Enter 返回） |
| Ctrl+P / Ctrl+N | 上一条 / 下一条输入历史 |
| F1..F7 | 帮助 / 工单 / 收件箱 / 额度 / 状态 / 历史 / 切换群聊-主会话 |

`/img` 在 Windows Terminal 等支持 Sixel 的终端里可直接显示真图；纯终端也可以用 `core/sixel_show.py <图片>` 单独查看。

## 数据与环境变量

| 变量 | 作用 |
|---|---|
| `AGENT_GROUP_DATA` | 数据目录（`room.sqlite` 等；默认 `core/`） |
| `AGENT_GROUP_PROVIDERS` | `providers.toml` 路径（默认仓库根） |
| `AGENT_GROUP_WIN_HOME` | Windows 侧 home（跨系统路径） |
| `AGENT_GROUP_BACKUP_REPO` / `..._BRANCH` | handoff 备份仓库（留空不备份） |

## 开发 / 测试

```sh
python3 demo/quickstart.py      # provider 链路
python3 demo/gateway_demo.py    # 外部 AI stdio 网关
python3 -m unittest discover -s tests -v
python3 -m py_compile core/room.py plugins/providers/__init__.py gateway/stdio.py
```

仓库当前状态：框架核心 + provider 插件接口 + stdio 网关 + demo 已可跑通；`core/` 中仍保留部分部署专用适配器（codex / qoder / superagent），后续继续收敛到 provider 接口。

## 许可

[MIT](LICENSE) + 附加条款：**不提供、不接受任何 Claude / Claude Code 接入**。
