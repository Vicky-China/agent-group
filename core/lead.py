"""User-selected global group leadership. Only terminal commands change it."""
from pathlib import Path
import tempfile,os,json
import duty
path=Path(__file__).resolve().with_name('leader.json')
labels={'codex':'codex','superagent':'SuperAgent','qoder':'Qoder','ollama':'Ollama'}
def selected():
 try:key=json.loads(path.read_text())['leader']
 except FileNotFoundError:return 'codex'
 if key not in labels:raise ValueError('群主设置损坏，请使用 leader reset')
 return key
def current(acting=None):
 k=selected()
 if k=='codex' and (duty.roster() if acting is None else acting):return 'superagent'
 return k
def clients(k):
 return {'codex-win','codex-wsl'} if k=='codex' else {k}
def role(k,leader):
 if k==leader or k in clients(leader):return '群主'
 if k=='superagent':return '副群主'
 if k in ('dsh-wsl','dsh-wsl-tui'):return '核心执行成员'
 return '群成员'
def roles(members,leader):
 return {k:role(k,leader) for k in members}
def change(arg):
 key=arg.strip().lstrip('@＠').lower()
 key={'reset':'codex','default':'codex','sa':'superagent','小灰':'codex'}.get(key,key)
 if key not in labels:raise ValueError('可选 @codex、@SuperAgent、@Qoder、@Ollama 或 reset')
 with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as f:
  json.dump(dict(leader=key),f);f.flush();os.fsync(f.fileno())
 os.replace(f.name,path)
 return info()
def chief():
 k=current()
 return 'codex-win' if k=='codex' else k
def info():
 k=selected();actual=current()
 return '指定群主 @'+labels[k]+(' · 当前由 @SuperAgent 代管' if actual!=k else ' · 已生效')+' · 默认回复 @SuperAgent'
def choices():
 return [(('@'+labels[k]).ljust(15)+('当前指定' if k==selected() else '设为全局群主'),k) for k in labels]

