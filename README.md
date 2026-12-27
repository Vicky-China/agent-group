# agent-group

[English](README.en.md)

agent-group 是一个可嵌入 Python 应用的本地多智能体框架。应用负责运行循环，框架负责话题、成员路由、消息持久化和并发调度。终端、MCP 和 stdio 网关是可选入口。默认由 SuperAgent 回复，点名可选择其他成员。

## 直接嵌入应用

在 Linux 或 WSL 使用 Python 3.11+，将仓库的 `core/` 加入 Python 模块搜索路径。首次导入前设置 `AGENT_GROUP_DATA` 和 `AGENT_GROUP_PROVIDERS`，分别指向专用数据目录和成员配置文件。以下示例使用仓库的 `examples/providers.toml`。

```python
from agent_group import Runtime

with Runtime() as app:
    topic = app.new_topic("评审")
    mid = app.send("@echo hello", topic=topic)
    reply = app.wait(mid, timeout=30)
    messages = app.snapshot(topic=topic)["messages"]
```

[完整离线示例](demo/quickstart.py) 使用临时目录，不需要启动 CLI、TUI 或模型服务。实际成员仍需各自的后端。默认 SuperAgent 依赖本机 DSH 服务。

- 每个进程使用一个数据目录，现有核心模块导入时会将进程 umask 设为 `077`。同一目录只允许一个宿主，重复打开会抛出 `BlockingIOError`。
- 在同一线程调用 Runtime。常驻应用可调用 `app.serve(stop_event)`，由其他线程设置停止事件。自行集成循环时建议每 0.8 秒调用 `app.tick()`，心跳超过 9 秒后发送会被拒绝。
- `wait` 会驱动整个房间，超时抛出 `TimeoutError`，不会取消或重发。继续等待请复用原消息 ID。退出上下文时会等待已启动的工作线程，尚未领取的消息保留在队列中。

## 快速验证

在 Linux 或 WSL 的 Ubuntu 中使用 Python 3.11+。两个演示只需标准库，使用临时目录，无需密钥、真实模型或后台服务。

```sh
git clone https://github.com/Vicky-China/agent-group.git
cd agent-group
python3 demo/quickstart.py
python3 demo/gateway_demo.py
```

第一个演示从 [示例配置](examples/providers.toml) 加载 `echo` 和 `echo2`，输出 `reply: ECHO:`。第二个演示注册 `extbot`，通过标准输入输出收发 JSON 行，成功时输出 `OK: external AI joined the room via stdio gateway`。

## 启动本地群聊

以下命令均在仓库根目录执行。两个终端使用相同的数据目录。终端一启动转发进程，保持运行。已有进程管理这个目录时无需再启动。

```sh
export AGENT_GROUP_DATA="$HOME/.local/share/agent-group"
python3 core/superagent.py host
```

终端二接入本机 `cat`。它会回显收到的内容，包括群聊上下文。

```sh
export AGENT_GROUP_DATA="$HOME/.local/share/agent-group"
python3 core/superagent.py ai add demo-cat /usr/bin/cat
python3 core/superagent.py ai test demo-cat
python3 core/superagent.py group "@demo-cat hello"
python3 core/superagent.py messages
python3 core/superagent.py ai remove demo-cat
```

**运行边界**：`host` 提供本机队列和成员转发。默认 SuperAgent 回复、主会话和工单管理另需已配置的 DSH SuperAgent 用户服务 `superagent-web.service`（本机 3091 端口，使用当前服务的登录入口）。仓库不会安装该服务。没有 DSH 时，请显式点名可用成员。Codex、Qoder 和 Ollama 分别需要本机已登录的 CLI 或运行中的 Ollama。

## 接入 AI

已安装的终端可用 `superagent` 代替 `python3 core/superagent.py`。在交互界面输入 `/ai` 查看成员和用法。下面以本机 Ollama 的 OpenAI 兼容接口为例，需已安装 `qwen3:8b`。

```sh
python3 core/superagent.py ai list
python3 core/superagent.py ai api local http://127.0.0.1:11434/v1 qwen3:8b
python3 core/superagent.py ai test local
python3 core/superagent.py group "@local hello"
python3 core/superagent.py ai remove local
```

- `/ai add 名称 可执行程序 [参数…]` 接入可信的本机 CLI。默认从标准输入传入提示词，从标准输出读取回答。
- `/ai api 名称 URL 模型 [密钥环境变量名]` 使用 Chat Completions。远端只用 HTTPS。最后一项填变量名，例如 `MY_AI_KEY`。测试进程与实际转发进程都需要能读取它。不要把密钥写入命令行、群消息或仓库。
- `/ai test 名称` 发送固定短请求，可能收费。`/ai remove 名称` 仅移除通过此入口添加的成员，保留历史。
- 更多方式见 [Python 与 TOML 插件](docs/PLUGIN_API.md) 和 [stdio 网关](docs/GATEWAY_STDIO.md)。支持 `@成员:模型`，例如 `@ollama:qwen3:8b`。网关用 `python3 core/superagent.py gateway extbot main` 启动，外部程序须通过管道收发消息。

## 终端与会话

全屏界面需要 `prompt_toolkit`。在终端二安装到虚拟环境中。可选图片功能另需 Pillow、支持 Sixel 的终端及用于 PDF 首页的 pdftoppm。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install prompt_toolkit
.venv/bin/python core/superagent.py
```

| 命令 | 功能 |
|---|---|
| `/new 标题`、`/resume`、Ctrl+R | 创建或恢复话题 |
| `/context` | 预览当前话题共享的公开前文 |
| `/leader`、`/leader @codex`、`/leader reset` | 查看、指定或重置全局群主 |
| `/inbox`、`/handoff`、`/duty` | 群请求、工作断点和代管状态 |
| `/trace`、Ctrl+O | 切换模型和工具调用提示 |
| `/img 路径`、F7 | 显示图片或切换群聊与主会话 |

点名只指定回复者。内置成员和插件的提示词可包含当前话题近期公开消息，切换到云端成员时这些内容可能离开本机。stdio 网关按协议接收目标消息。请勿在群里发布敏感信息。

## 配置与测试

- `AGENT_GROUP_DATA` 指定数据目录（默认 `core/`），包含 SQLite、群主设置和 CLI 管理的 `ai.json`。建议放在仓库外。
- `AGENT_GROUP_PROVIDERS` 指定 TOML 插件配置，默认仓库根目录 `providers.toml`。参见 [配置模板](providers.toml.example)。
- `AGENT_GROUP_WIN_HOME` 指定跨系统计量读取的 Windows 用户目录。完整监测、自动备份和定时接管需要另行部署服务，克隆后不会自动启用。

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q core gateway plugins demo
```

## 许可

[LICENSE](LICENSE) 包含 MIT 条款和 No-Claude 附加限制。
