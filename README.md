# agent-group

[English](README.en.md)

agent-group 是面向 Linux / WSL 的 Python 多模型协作框架。调用者担任本次群主。应用可以嵌入运行时、通过 MCP 管理任务，或通过 JSON 行接入外部成员。需要 Python 3.11+。

## 运行框架

从仓库根目录运行以下离线示例，无需密钥和模型服务。

```sh
python3 demo/quickstart.py
python3 demo/gateway_demo.py
python3 -m unittest discover -s tests -v
```

在首次导入前把 `core/` 加入 Python 模块搜索路径，设置 `AGENT_GROUP_DATA` 为独立数据目录，`AGENT_GROUP_PROVIDERS` 指向 [示例配置](examples/providers.toml)。

```python
from agent_group import Runtime

with Runtime("echo") as app:
    app.report_quota("local")
    topic = app.new_topic("测试")
    mid = app.send("hello", topic=topic)
    reply = app.wait(mid, timeout=30)
    members = app.roster()["members"]
```

- `Runtime("模型或成员名")` 由可信应用绑定身份。默认消息和 `@群主` 发给调用者，点名其他成员只改变回复者。消息保存当时的群主，重启宿主不会改写排队消息的身份。
- `Runtime(None)` 只托管队列。每个数据目录同时只允许一个宿主。常驻程序在上下文中调用 `app.serve(stop_event)`，也可以每 0.8 秒调用 `app.tick()`。心跳超过 9 秒即离线。所有运行时操作在同一线程执行。
- `wait` 驱动整个房间。超时后可复用消息 ID，退出时等待在途线程。配置按进程加载，导入会把 umask 设为 077。
- 点名云端成员时，同话题近期公开消息和共享记忆可能一起发送。只向获准的成员提供非敏感内容。

## MCP 与权限

由可信宿主启动 `python3 core/group.py serve <成员名>`，每个调用者单独绑定进程。MCP 不会自动启动房间宿主。委派任务需关联已授权的 active 断点。通过 `request` 直接指定目标成员。仅发起者可审批、调用或恢复自己的请求。接收者可接受和回复。云端调用仍需显式授权，DSH 仍需先确认、再审批、再执行。身份参数和本地数据库都属于受信任边界，不提供远程认证。

## 剩余额度

在 MCP 中先调用 `report_quota`，例如 `{"unit":"credits","remaining":18.5}`。只能上报自身。发起请求、群内发言、接受或回复前需要有效报告或自动计量。通过 `roster` 查看每位成员的 `quota`，单条任务返回目标成员额度。

| unit | remaining |
| --- | --- |
| percent | 0 到 100 的剩余百分比 |
| credits、tokens、requests | 非负剩余量 |
| local | 本地推理，不计云额度，省略数值 |
| unknown | 无法获取，省略数值 |

手动报告 15 分钟后失效。可用的本机计量取尚未重置且采样有效的窗口，显示最低剩余百分比。未知额度以 null 显示。已知为零时阻止框架内置调用。使用量记录不能推算准确账单。插件可在返回值中提供 `quota` 对象，未报告且无计量时显示 unknown。参见 [插件接口](docs/PLUGIN_API.md) 和 [外部成员协议](docs/GATEWAY_STDIO.md)。

## 本地 Ollama

仅在推理时检查本机服务。端口拒绝连接时加锁启动，等待 API 就绪，再核对指定模型。优先使用可执行的 Linux Ollama，WSL 也可启动 Windows Ollama 并读取 Windows 的 OLLAMA_MODELS。默认端口 11434，可在导入前设置 `AGENT_GROUP_OLLAMA_PORT`。服务已有响应但模型为空时，请检查模型目录或指定独立端口。框架不会杀掉已有服务、下载模型、重发推理或改用云端。

## 迁移

终端页面、固定群主、副群主、代管和二次派单已移除。旧版启动脚本需要改为嵌入 Runtime。SuperAgent 仍可作为普通成员使用。旧数据库保留历史消息，新增 leader 字段。旧版未选定目标的调度请求需由发起者核对并关闭，再按授权直接创建新请求。

[许可条款](LICENSE)
