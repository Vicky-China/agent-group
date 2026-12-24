"""Per-session acting lead; independent of model quota and GitHub."""
import sys,os,time,sqlite3,json,fcntl,hashlib,re
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime,timezone
os.umask(0o077)
sys.path.insert(0,str(Path(__file__).resolve().parent))
import handoff as h
root=h.base
def stamp():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def fingerprint(s):return hashlib.sha256(s.lower().encode()).hexdigest()
def valid(s):return isinstance(s,str) and bool(re.fullmatch('[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}',s))
@contextmanager
def db():
 c=sqlite3.connect(root/'duty.sqlite',timeout=8);c.row_factory=sqlite3.Row
 try:
  with c:
   c.execute('create table if not exists links(session text,task text,rev int,primary key(session,task))')
   c.execute('create table if not exists duty(session text,client text,task text,original text,rev int,changed text,note text,primary key(session,task))')
   c.execute('create table if not exists signals(k text primary key,ts real)')
   yield c
 finally:c.close()
def link(session,task,rev):
 if not valid(session):raise ValueError('无效会话标识')
 with db() as c:c.execute('insert or replace into links values(?,?,?)',(fingerprint(session),task,rev))
def roster():
 with db() as c:
  return [dict(r) for r in c.execute("select client,task,rev,changed,note from duty where task!='' order by changed desc")]
def identity(client):return 'codex-win' if client=='Windows-codex' else 'codex-wsl'
def take(client,sid,event,binding,ts):
 if client not in ('Windows-codex','WSL-codex') or not valid(sid):return
 if ts and (ts<time.time()-1800 or ts>time.time()+120):return
 code=fingerprint(sid);sender=identity(client)
 with db() as c:
  if not c.execute('insert or ignore into signals values(?,?)',(event,time.time())).rowcount:return
  c.execute('delete from signals where ts<?',(time.time()-86400*14,))
  links=dict(c.execute('select task,rev from links where session=?',(code,)))
  if binding:
   r=h.call('read',binding)
   if r['rev']==binding['rev']+1 and all(r.get(k)==v for k,v in binding.items() if k!='rev'):links[r['id']]=r['rev']
  found=[]
  for task,rev in links.items():
   r=h.call('read',dict(id=task))
   if r['rev']!=rev or r.get('state')!='active' or not r['owner'].lower().startswith('codex'):continue
   if ts and datetime.fromisoformat(r['updated']).timestamp()>ts+2:continue
   prev=r['owner']
   r.update(owner='SuperAgent@'+sender,takeover=True)
   try:out=h.call('save',r)
   except ValueError:continue
   c.execute('insert or replace into duty values(?,?,?,?,?,?,?)',(code,client,task,prev,out['rev'],stamp(),'已接管，核对授权队列'))
   found.append(task)
  if found:c.execute("delete from duty where session=? and task=''",(code,))
  if not found and not c.execute('select 1 from duty where session=?',(code,)).fetchone():
   c.execute('insert into duty values(?,?,?,?,?,?,?)',(code,client,'','',0,stamp(),'副群主值班，未匹配有效断点，不派单'))
  return found
def handback(me,task,rev):
 import lead
 if me not in lead.clients(lead.current()):raise ValueError('仅群主能收回')
 import group as g
 with db() as c:
  c.execute('begin immediate')
  if task=='unbound':
   c.execute("delete from duty where task='' and client=?",('Windows-codex' if me=='codex-win' else 'WSL-codex',))
   return {'cleared':me}
  d=c.execute('select * from duty where task=?',(task,)).fetchone()
  if not d:raise ValueError('未接管')
  with g.db() as gc:
   gc.execute('begin immediate')
   if gc.execute("select 1 from requests where task=? and state='running'",(task,)).fetchone():raise ValueError('还有执行中请求')
   r=h.call('read',dict(id=task))
   if r['rev']!=rev or r.get('owner')!='SuperAgent@'+identity(d['client']):raise ValueError('需重新核对断点及归属')
   r.update(owner=d['original'],takeover=True)
   ans=h.call('save',r)
   c.execute('delete from duty where task=?',(task,))
   return ans
def tick():
 import group as g
 with db() as c:ds=list(c.execute("select * from duty where task!='' order by changed"))
 for d in ds:
  task=d['task'];sender=identity(d['client'])
  r=h.call('read',dict(id=task))
  if r.get('owner')!='SuperAgent@'+sender or r.get('state')!='active':
   with db() as c:c.execute('delete from duty where task=? and rev=?',(task,d['rev']))
   continue
  note='保管断点，等待已授权请求或群主收回'
  with g.db() as gc:
   running=gc.execute("select 1 from requests where task=? and state='running'",(task,)).fetchone()
   rows=list(gc.execute("""select r.*,x.options,x.chosen from requests r join dispatch x on x.id=r.id
    where task=? and sender=? and created<=? and state not in ('closed','done') order by created""",(task,sender,d['changed'])))
  work=False
  if running:note='已有执行中请求，不重复调用'
  elif r['rev']!=d['rev']:note='断点已更新，等待复核'
  elif rows:
   a=rows[0];i=a['id'];route=a['chosen'] or a['options'].split(',')[0]
   if a['state']=='failed':note='请求失败，等待复核，不重试'
   elif route=='dsh-wsl' and a['state']!='approved':note='等待 Codex 审批，不自动发起 DeepSeek'
   elif a['state'] not in ('pending','approved'):note='等待已有请求回报'
   elif len(a['options'].split(','))>1 and not a['chosen']:note='多候选尚未选定，等待明确路由'
   elif route not in g.routes:note='原路由不可用'
   else:
    try:
     if not a['chosen']:g.handle('superagent','act',dict(id=i,action='dispatch',route=route))
     result=g.handle('superagent','act',dict(id=i,action='invoke',allowCloud=True,autoDuty=d['rev']))
     note='请求已回报，结果在群收件箱' if result['state']=='done' else '调用失败，等待复核'
     work=True
    except (ValueError,KeyError):note='请求或权限已变化，等待复核'
  with db() as c:
   if not rows and d['note'].startswith('请求已回报'):note=d['note']
   c.execute('update duty set note=? where session=? and task=? and rev=?',(note,d['session'],task,d['rev']))
  if work:break
if __name__=='__main__':
 with open(root/'duty.lock','a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  tick()
