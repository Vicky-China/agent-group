"""Local SuperAgent service protocol. No console or TUI dependencies."""
import http.client,json,re,subprocess,time,uuid
from http.cookies import SimpleCookie
from pathlib import Path
home=Path.home()
unit='superagent-web.service'
class Problem(Exception):pass
def check(*args):
 return subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=7).stdout.strip()
def system(*args):return check('systemctl','--user',*args)
def sanitize(t):
 return re.sub(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]','',re.sub(r'(?i)(token=|bearer )[a-zA-Z0-9%._+/-]+',r'\1[hidden]',str(t)))
class Agent:
 def __init__(self):
  invocation=system('show',unit,'-p','InvocationID','--value')
  if not re.fullmatch('[a-f0-9]{32}',invocation) or system('is-active',unit)!='active':raise Problem('服务未运行，可用 superagent start 启动。')
  log=check('journalctl','--user','-u',unit,'_SYSTEMD_INVOCATION_ID='+invocation,'--no-pager','-o','cat','-g','dsh web: http','-n','2')
  links=re.findall(r'dsh web: http://(?:127\.0\.0\.1|localhost):3091/(\?token=[^\s]+)',log)
  if not links:raise Problem('当前服务没有可用的本地登录入口。请检查服务日志权限。')
  self.cookie=''
  r,_=self.raw('GET','/'+links[-1])
  jar=SimpleCookie()
  for v in r.headers.get_all('Set-Cookie',[]):jar.load(v)
  if r.status not in (302,303,307,308) or not jar:raise Problem('服务拒绝本机登录，请检查当前服务实例。')
  self.cookie='; '.join(k+'='+v.value for k,v in jar.items())
  self.state=self.api('state');self.sid=self.state.get('masterId')
 def raw(self,method,path,obj=None):
  c=http.client.HTTPConnection('127.0.0.1',3091,timeout=10)
  try:
   c.request(method,path,None if obj is None else json.dumps(obj).encode(),{'Cookie':self.cookie,'Origin':'http://127.0.0.1:3091','x-orchestrator-request':'1','Content-Type':'application/json'})
   r=c.getresponse();return r,r.read()
  finally:c.close()
 def req(self,path,body=None):
  r,b=self.raw('GET' if body is None else 'POST',path,body)
  if r.status==401:raise Problem('本机会话已失效，请重新打开 superagent。')
  if r.status!=200:raise Problem('本机服务返回 HTTP '+str(r.status)+'，未重试。')
  return json.loads(b)
 def api(self,path,body=None):return self.req('/orchestrator/api/'+path,body)
 def rpc(self,method,**request):
  name='session/'+method
  v=self.req('/api/'+name,dict(type='client-request',rpcId=str(uuid.uuid4()),method=name,payload={'args':{'request':request}}))['result']
  if not v['ok']:raise Problem(sanitize(v['error']['code']+' '+v['error']['message'])[:180])
  return v['value']
 def page(self,before=None):
  opts={} if before is None else {'beforeSeq':before}
  return self.rpc('page',address=dict(kind='session',sessionId=self.sid),maxMessages=40,**opts)
def events(page):
 return [r['event'] for r in page['records'] if r.get('event')]
def texts(e):
 parts=e.get('data',{}).get('message',{}).get('content',[])
 return '\n'.join(x.get('text','') for x in parts if isinstance(x,dict) and x.get('type')=='text').strip()
def turn(page,rid):
 found=False;answer=[];tid=None
 for e in events(page):
  d=e.get('data',{});kind=e['type']
  if kind=='turn/start' and not found:tid=d.get('turn')
  if kind=='user/message' and (d.get('source') or {}).get('rpcId')==rid:found=True
  if not found:continue
  if kind=='turn/start' and tid is None:tid=d.get('turn')
  if d.get('turn') is not None and tid is not None and d['turn']!=tid:continue
  if kind=='assistant/message' and texts(e):answer.append(texts(e))
  if kind=='turn/end':return d['reason'].get('kind','ended'),'\n'.join(answer)
 return ('running' if found else 'waiting'),'\n'.join(answer)
def activity(page,rid):
 found=False;calls={};model='';order=[];turnid=None
 def name(x):return re.sub('[^a-zA-Z0-9_:.@/-]','',str(x))[:55]
 def brief(d):
  a=d.get('arguments')
  if isinstance(a,str):
   try:a=json.loads(a)
   except Exception:return ''
  if isinstance(a,dict):
   for k in ('description','command','path','file_path','pattern','query','prompt','message'):
    v=a.get(k)
    if v:return str(v).replace('\n',' ')[:20]
  return ''
 for e in events(page):
  t=e['type'];d=e.get('data') or {}
  if not found:
   if t=='turn/start':turnid=d.get('turn')
   if t=='user/message' and (d.get('source') or {}).get('rpcId')==rid:found=True
   continue
  if t=='turn/start' and turnid is None:turnid=d.get('turn')
  if turnid is not None and d.get('turn') not in (None,turnid):continue
  if t=='request/context':model=name(d.get('model') or model)
  if t=='assistant/message':model=name(((d.get('message') or {}).get('source') or {}).get('model') or model)
  if t=='tool/call':
   k=d.get('callId')
   if k and k not in calls:order.append(k);calls[k]=[name(d.get('name','tool')),brief(d),'…']
  if t=='tool/result':
   m=d.get('message') or {};k=m.get('toolCallId')
   if k in calls:calls[k][2]='失败' if m.get('isError') else '完成'
  if t=='turn/end':break
 if not found:return '等待调度'
 label=('模型 '+model if model else 'SuperAgent · 处理中')
 if not order:return label
 out=[label+' · 工具 '+str(len(order))]
 if len(order)>12:out.append('…前 '+str(len(order)-12)+' 次省略')
 for k in order[-12:]:
  nm,br,st=calls[k]
  out.append(nm+('「'+br+'」' if br else '')+' '+st)
 return '\n'.join(out)
def wait(a,rid,seconds,notify=None,stop=None):
 until=time.monotonic()+seconds
 while True:
  if stop and stop.is_set():return
  page=a.page()
  state,answer=turn(page,rid)
  if state=='waiting' and page.get('hasMore') and (home/'.local/state/superagent-cli'/rid).exists():
   started=(home/'.local/state/superagent-cli'/rid).stat().st_mtime
   for _ in range(8):
    seen=events(page)
    if not seen or not page.get('hasMore') or (seen[0].get('time') or 0)<(started-15)*1000:break
    older=a.page(seen[0]['seq'])
    page=dict(records=older['records']+page['records'],hasMore=older.get('hasMore'))
    state,answer=turn(page,rid)
    if state!='waiting':break
  if stop and stop.is_set():return
  if getattr(a,'trace',None):a.trace(activity(page,rid))
  if notify:notify(state,answer)
  if state not in ('waiting','running'):
   return state,answer
  if time.monotonic()>=until:raise Problem('仍在等待或已超出最近记录范围。用 superagent reply '+rid+' 查询，不要重复发送。')
  if stop:stop.wait(.85)
  else:time.sleep(1.3)
def submit(a,text,on_request=None):
 if not text.strip():raise Problem('消息不能为空。')
 if len(text)>24000:raise Problem('请将消息分段，每段最多 24000 字符。')
 if not a.sid:raise Problem('主会话尚未准备完成。')
 rid='cli-'+uuid.uuid4().hex
 directory=home/'.local/state/superagent-cli'
 directory.mkdir(parents=True,exist_ok=True,mode=0o700)
 with (directory/rid).open('x') as f:f.write(str(time.time()))
 if on_request:on_request(rid)
 body='[本机终端 · 用户直接消息] 仅在此主会话中回答。除非本条用户消息明确要求，否则不要向 QQ、微信、GitHub 或其他对外渠道发送内容，不要建立外部工单。\n'+text
 v=a.rpc('prompt',sessionId=a.sid,requestId=rid,mode='queue',content=[dict(type='text',text=body)])
 if not v.get('accepted'):raise Problem('未确认接收，不自动重试。')
 return rid
