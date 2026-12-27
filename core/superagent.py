#!/usr/bin/python3 -I
"""SuperAgent local terminal client."""
import sys,os,subprocess,json,uuid,time,re,http.client,sqlite3,socket
from pathlib import Path
from http.cookies import SimpleCookie
os.umask(0o077)
home=Path.home()
code=Path(__file__).resolve().parent
base=Path(os.environ.get('AGENT_GROUP_DATA',code)).expanduser().resolve()
sys.path.insert(0,str(code))
import superagent_client as client
from superagent_client import Agent,Problem,check,system,sanitize,events,texts,turn,activity,unit

def submit(a,text,quiet=False):
 def announce(rid):print('请求 '+rid,file=sys.stderr,flush=True)
 return client.submit(a,text,None if quiet else announce)

def wait(a,rid,seconds,notify=None,stop=None):
 result=client.wait(a,rid,seconds,notify,stop)
 if notify or result is None:return
 state,answer=result
 if answer:print(sanitize(answer))
 if state!='completed':raise Problem('本轮状态 '+sanitize(state)+'，请用 status 核对。')
 if not answer:print('本轮已结束，未返回文本。')

def send(a,text,seconds):
 rid=submit(a,text)
 if seconds>0:wait(a,rid,seconds)
 else:print(rid)
def latest():
 files=list((home/'.local/state/superagent-cli').glob('cli-*'))
 if not files:raise Problem('本机没有发信记录。')
 return max(files,key=lambda f:f.stat().st_mtime_ns).name
def tickets(a,mode):
 def rows(state):
  off=0
  while True:
   v=a.api('tickets?state='+state+'&offset='+str(off))
   yield from v['items']
   off=v.get('next_offset')
   if off is None or not v['items']:break
 data=list(rows('open'))
 if mode!='open':data+=list(rows('ended'))
 if mode not in ('open','all'):
  if not mode:raise Problem('请指定工单 ID 前缀。')
  data=[r for r in data if r['id'].startswith(mode)]
  if len(data)!=1:raise Problem('工单不存在或前缀不唯一。')
 for x in data:
  print(sanitize(f"{x['id'][:12]}  {x['stage']:<10}  {x['title']}"))
  if mode not in ('open','all'):
   print(sanitize(x.get('summary') or '暂无报告'))
   print('更新',sanitize(x['updatedAt']),'· 交办',sanitize(x['assignments']),'· 输入',sanitize(x['inputs']))
 if not data:print('暂无工单。')
def active(port):
 try:
  with socket.create_connection(('127.0.0.1',port),timeout=.6):return True
 except OSError:return False
def status(a):
 x=a.state;l=x['load']
 print('SuperAgent  ·  127.0.0.1:3091  ·  已连接')
 print('工单执行器', '暂停' if x['paused'] else '运行中','| 执行',l['running'],'/',l['maxWorkers'],'| 排队',l['queued'])
 model=a.api('models').get('default') or {}
 print('默认模型',sanitize(model.get('model','未知')))
 print('QQ 本地桥 9400','正在监听' if active(9400) else '未监听')
 for item in a.api('sources'):
  if item['id'] not in ('weixin','github'):continue
  details=' '.join(str(t.get('detail','')) for t in item.get('health',[]) if isinstance(t,dict))
  label='微信' if item['id']=='weixin' else 'GitHub'
  hint='，监听异常' if 'could not watch' in details else '，当前 gh 不支持 --slurp' if 'unknown flag: --slurp' in details else ''
  print(label, sanitize(str(item['state'])+hint))
 print('回传通道',sanitize(x.get('health',{}).get('reply',{}).get('state','未知')))
 print('交接监测',system('is-active','agent-handoff-watch.timer'),'· 代管',system('is-active','agent-failover.timer'))
def group_command(cmd,arg):
 sys.path.insert(0,str(code))
 import group as g
 if cmd=='duty':
  v=g.duty.roster()
  if not v:print('当前没有代管任务。')
  for r in v:print(sanitize(' · '.join([r['client'],r.get('task') or '未绑定',r['note']])))
 elif cmd=='handoff':
  v=g.h.call('read',dict(id=arg)) if arg else g.h.call('list',{})
  print(sanitize(json.dumps(v,ensure_ascii=False,indent=2)))
 elif cmd=='quota':
  print(sanitize(json.dumps(json.loads((base/'quota.json').read_text()),ensure_ascii=False,indent=2)))
 else:
  v=g.handle('superagent','inbox',dict(id=arg) if arg else {'all':True})
  if arg:print(sanitize(json.dumps(v,ensure_ascii=False,indent=2)))
  else:
   for x in v:print(sanitize(f"{x['id']}  {x['state']}  {x['sender']} → {x['target']}  {x['task']}"))
   if not v:print('暂无群组请求。')
def chatcli(key,arg,topic='main'):
 sys.path.insert(0,str(code))
 import room
 if key=='context':
  data=room.public_context(topic)
  for item in data:
   print(sanitize(f"#{item['id']}  {item['from']}"+(' → '+item['to'] if 'to' in item else '')+'  '+item['text']))
  if not data:print('暂无可共享的前文。')
  return
 if key=='messages':
  x=room.snapshot(topic=topic,after=0 if arg=='all' or not (base/'room-start').is_file() else int((base/'room-start').read_text()),limit=24)
  for r in x['messages']:
   print(sanitize(f"#{r['id']}  {room.names.get(r['author'],r['author'])} → {room.names.get(r['target'],r['target'])}  [{r['state']}]  {r['body']}"))
  if not x['messages']:print('还没有群消息。')
  return
 try:
  target,text=room.parse(arg)
  i=room.post('user',text,target,topic)
 except ValueError as e:raise Problem(str(e))
 print(f"#{i}  已提交 · {room.names[target]}",file=sys.stderr,flush=True)
 if key=='post':return
 for _ in range(215):
  with room.connect() as c:
   ans=c.execute('select * from msgs where parent=?',(i,)).fetchone()
   status=c.execute('select state from msgs where id=?',(i,)).fetchone()[0]
  if ans:
   if sys.stderr.isatty():
    with room.connect() as c:info=c.execute('select trace,elapsed from msgs where id=?',(i,)).fetchone()
    if info and info['trace']:print('\x1b[2m↳ '+sanitize(info['trace'])+f" · {info['elapsed'] or 0:.1f}s"+'\x1b[0m',file=sys.stderr)
   if ans['state']=='failed':raise Problem(ans['body'])
   print(sanitize(ans['body']));return
  if status in ('interrupted','expired'):raise Problem('消息未完成，未自动重发。')
  time.sleep(1)
 raise Problem('等待超时，使用 superagent messages 查看记录。')
HELP="""SuperAgent  ·  本机终端
  superagent                       交互界面，输入 / 打开菜单，F1 帮助
  superagent group "@codex 你好"     通过 SuperAgent 点名并等回复
  superagent post "消息"             只发到群；不点名由 SuperAgent 回复
  superagent messages                查看最近群消息
  superagent context [--session ID]   预览将共享的近期公开发言
  superagent leader [@成员|reset]   查询、设置或恢复群主（本机全局）
  superagent leader list            列出可选成员
  superagent resume [ID|--last]    恢复会话，省略 ID 打开选择器
  superagent new [标题]             新建会话
  superagent sessions              查看本机群聊会话
  superagent group --session ID "消息"  在指定会话提问
  superagent plain                 简洁对话模式
  superagent ask "问题"            发送并等待回答
  superagent send "任务"           仅提交，返回请求 ID
  superagent reply [请求ID]        等待指定或上次回复
  superagent status                连接、模型和通道状态
  superagent tickets [all]         未关闭工单或全部工单
  superagent show 工单ID前缀       查看报告
  superagent inbox [群请求ID]      代管收件箱
  superagent handoff [任务ID]      查看断点
  superagent duty | quota          代管状态或本机用量
  superagent ai list               管理外部 AI，查看接入方式
  superagent ai add 名称 命令       接入 WSL 命令行程序
  superagent ai api 名称 URL 模型   接入 OpenAI 兼容接口
  superagent host                  启动本机群聊转发进程\n  superagent gateway 名称 [话题]    启动 stdio 外部成员网关
  superagent providers             列出已接入的 AI provider（providers.toml / providers/）
  superagent start                 启动已安装的本机服务
交互模式下可用 /status、/tickets、/show、/inbox、/duty、/handoff、/quota、/reply、/help、/exit。
主会话会保存输入，可能使用 DeepSeek 额度。Ctrl+C 仅停止终端等待，不取消任务。"""
def run(a,key,arg,seconds):
 if key in ('help','-h','--help','?'):print(HELP)
 elif key in ('inbox','duty','handoff','quota'):group_command(key,arg)
 elif key=='providers':
  sys.path.insert(0,str(code))
  import room
  room.initialize()
  pr=room.providers()
  if pr is None:print('没有加载到 provider 接口');return
  names=room.provider_names()
  if not names:print('还没有 provider：在 providers.toml 添加 [provider.xxx] 或在 providers/ 放一个 .py');return
  for n in names:
   try:
    m=pr.discover()[n]
    caps=getattr(m,'CAPS',{}) or {}
    ms=getattr(m,'MODELS',None)
    if ms is None and hasattr(m,'models'):ms=m.models()
    ms=list(ms or [])
    av=m.available() if hasattr(m,'available') else True
    print(sanitize(f"{n:<10} {'可用' if av else '不可用'}  models={'/'.join(map(str,ms)) or '—'}  caps={caps}"))
   except Exception as e:print(sanitize(f'{n}: {e}'))
 elif key=='status':status(a)
 elif key=='tickets':
  if arg not in ('','open','all','--all'):raise Problem('用法：tickets [all]')
  tickets(a,'all' if arg in ('all','--all') else 'open')
 elif key=='show':
  if not re.fullmatch('[0-9a-fA-F-]{4,64}',arg):raise Problem('工单 ID 至少填写前 4 位。')
  tickets(a,arg.lower())
 elif key in ('ask','send'):send(a,arg,seconds if key=='ask' else 0)
 elif key=='reply':
  rid=arg or latest()
  if not re.fullmatch('cli-[0-9a-f]{32}',rid):raise Problem('请求 ID 格式错误。')
  wait(a,rid,seconds)
 else:raise Problem('未知命令，使用 superagent help。')
initial_topic='main'
choose_topic=False
topic_explicit=False
def main():
 global initial_topic,choose_topic
 args=sys.argv[1:]
 key=args[0] if args else 'chat';arg=' '.join(args[1:])
 if key=='host':
  sys.path.insert(0,str(code))
  import room,group
  print('Room host ·',base,flush=True)
  return room.host(group)
 if key=='gateway':
  os.execv(sys.executable,[sys.executable,'-I','-B',str(code.parent/'gateway/stdio.py'),*args[1:]])
 if key=='ai':
  sys.path.insert(0,str(code))
  import ai_manage
  try:
   for title,value in ai_manage.run(args[1:]):print(sanitize(title+'  '+value))
  except (ValueError,OSError) as e:raise Problem(str(e))
  return
 if key=='leader':
  sys.path.insert(0,str(code))
  import lead
  try:
   if arg=='list':
    for label,_ in lead.choices():print(label)
   elif arg:print(lead.change(arg))
   else:print(lead.info())
  except ValueError as e:raise Problem(str(e))
  return
 if key in ('resume','new','sessions','group','post','messages','context','chat','tui'):
  sys.path.insert(0,str(code))
  import room
  room.initialize()
  try:
   interactive=sys.stdin.isatty() and sys.stdout.isatty()
   if key=='sessions' or (key=='resume' and not arg and not interactive):
    for r in room.sessions():print(sanitize(f"{r['id']:<12} {('99+' if r['n']>100 else str(r['n'])):>4} 条  {r['title']}"))
    return
   if key in ('new','resume'):
    global topic_explicit
    topic_explicit=True
    if key=='new':initial_topic=room.new_topic(arg)['id']
    elif arg:initial_topic=room.select_topic(arg)['id']
    else:choose_topic=True
    if not interactive:print(initial_topic);return
    key='chat';arg=''
   elif key in ('group','post','messages','context') and args[1:2]==['--session']:
    if len(args)<3:raise Problem('缺少会话 ID')
    topic_explicit=True
    initial_topic=room.select_topic(args[2])['id'];arg=' '.join(args[3:])
  except ValueError as e:raise Problem(str(e))
 if key in ('ask','send') and arg.startswith(('@','＠')):key='group' if key=='ask' else 'post'
 if key in ('group','post','messages','context') and (arg or key in ('messages','context')):
  return chatcli(key,sys.stdin.read() if arg=='-' else arg,initial_topic)
 if key=='group':key='chat'
 if key in ('help','-h','--help','?','inbox','duty','handoff','quota','providers'):return run(None,key,arg,0)
 if key=='start':
  subprocess.run(['systemctl','--user','start',unit],check=True,timeout=35)
  for _ in range(25):
   if active(3091):break
   time.sleep(.5)
  key='status'
 if key in ('chat','tui') and sys.stdin.isatty() and sys.stdout.isatty() and os.getenv('TERM')!='dumb' and os.getenv('SA_PLAIN')!='1':
  if initial_topic=='main' and not topic_explicit:
   try:
    sys.path.insert(0,str(code))
    import room
    room.initialize()
    initial_topic=room.new_topic('')['id']
   except Exception:pass
  lib=code
  sys.path.insert(0,str(lib))
  try:import sa_tui
  except ImportError as err:print('未加载终端组件，使用简洁模式：',err.name,file=sys.stderr)
  else:return sa_tui.start(sys.modules[__name__])
 if key in ('plain','tui'):key='chat'
 a=Agent()
 if key!='chat':
  if key in ('ask','send') and arg=='-':arg=sys.stdin.read()
  return run(a,key,arg,180)
 print('SuperAgent  ·  主会话已连接    /help 帮助    /exit 退出')
 print('消息将写入共享主会话，可能消耗模型额度。')
 while True:
  try:
   line=input('你 › ').strip()
   if not line:continue
   if line in ('/exit','/quit'):break
   if line.startswith('//'):send(a,line[1:],180);continue
   if line=='/leader' or line.startswith('/leader '):
    sys.path.insert(0,str(code))
    import lead
    try:print(lead.change(line[8:]) if line[8:].strip() else lead.info())
    except ValueError as e:print(str(e))
    continue
   if line.startswith('/'):
    op,_,param=line[1:].partition(' ')
    run(a,op,param.strip(),180)
   else:send(a,line,180)
  except Problem as e:print(sanitize(e),file=sys.stderr)
  except (EOFError,KeyboardInterrupt):print();break
if __name__=='__main__':
 try:main()
 except (EOFError,KeyboardInterrupt):print('已退出等待。');sys.exit(130)
 except Problem as e:print(sanitize(e),file=sys.stderr);sys.exit(1)
 except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError,http.client.HTTPException,sqlite3.Error) as e:
  print('本机连接或数据异常（'+type(e).__name__+'）。运行 superagent status 或 superagent start，已发送的请求请用 reply 核对。',file=sys.stderr);sys.exit(1)
