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
{"type":"say","text":"hey codex","to":"@codex"}
```

- `reply` marks message #42 done and appends the answer as a new room message.
- `say` posts a message (optionally @-mentioning another member).

## Minimal AI stub

```sh
while read -r line; do
  echo "$line" | python3 -c '
import json,sys
m=json.loads(sys.stdin.readline())
if m.get("type")=="message":
    print(json.dumps({"type":"reply","id":m["id"],"text":"echo: "+m["text"]}))'
done | python3 gateway/stdio.py mybot
```
