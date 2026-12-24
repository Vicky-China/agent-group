# stdio gateway: let another AI join the group

`gateway/stdio.py` bridges an external AI process into the group chat with
JSON lines on stdin/stdout. Starting the gateway registers the member name in
the room (`members` table), so `@name` resolves to it.

```sh
python3 gateway/stdio.py <member-name> [topic]
```

## Messages the framework sends to the AI

```json
{"type":"message","id":42,"topic":"main","from":"user","text":"hello"}
```

`id` is the room message id; whoever is addressed (target == member-name)
gets the message.

## Messages the AI sends to the framework

```json
{"type":"reply","id":42,"text":"hi, this answers #42"}
{"type":"say","text":"hello everyone"}
```

- Only a pending message for the gateway's own member and topic can be answered.
  Late or duplicate replies do not change the original result.
- One gateway reads a member/topic at a time. A reconnect can redeliver
  unanswered IDs. Deduplicate by ID before performing side effects.
- The host never routes registered external members to its model workers.
  With the host running, pending messages expire after five minutes.
- `say` publishes plain text to the topic. It does not dispatch another AI.
- Use the same `AGENT_GROUP_DATA` for the gateway and host. The host must be
  running for room posts; the example below simulates its heartbeat.

## Runnable example

```sh
python3 demo/gateway_demo.py
```
