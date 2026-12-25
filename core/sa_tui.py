"""Terminal view for the existing local SuperAgent connection."""
import os,sys,time,io,json,re,threading,queue,contextlib,datetime,math
from pathlib import Path
from prompt_toolkit import Application
from prompt_toolkit.layout import Layout,HSplit,VSplit,Window,Dimension
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.processors import AfterInput,ConditionalProcessor
from prompt_toolkit.widgets import TextArea
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.styles import Style,DynamicStyle
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.output import ColorDepth
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.filters import Condition

from prompt_toolkit.document import Document
from prompt_toolkit.application import run_in_terminal


menu=[('ai','接入与管理 AI',''),
 ('leader','指定全局群主',''),
 ('resume','恢复会话','Ctrl+R'),('context','共享上下文',''),('new','新建会话',''),('trace','切换调用提示','Ctrl+O 展开/折叠'),
 ('group','AI 群聊','F7'),('main','SuperAgent 主会话','F7'),('members','群成员与点名',''),
 ('tickets','工单中心','F2'),('inbox','群组收件箱','F3'),('quota','额度与用量','F4'),('status','服务与通道','F5'),
 ('history','本机终端对话','F6'),('handoff','查看任务断点',''),('duty','副群主代管状态',''),('reply','上次回复或指定请求',''),('img','渲染图片/PDF',''),('show','输入工单编号',''),('remember','写入共享记忆',''),('memory','查看共享记忆',''),
 ('help','快捷键与指令','F1'),('clear','清空当前屏幕','Ctrl+L'),('theme','切换深浅配色',''),('reconnect','重连本机服务',''),
 ('rename','重命名当前会话',''),('exit','退出终端','Ctrl+D')]
titles=dict((k,v) for k,v,_ in menu)
THEMES={
 'mist-dark':(False,('#52dfc2','#e1e8f5','#97a9be','#ffc481','#163f43','#1c293c','#ff9596','#485e75')),
 'mist-light':(True,('#3F6CC4','#343945','#626978','#8A6A00','#D5DEF2','#DCE4FB','#C65D6B','#A6ADBA')),
 'pink-night':(False,('#F27BA6','#F0E4E9','#A8929C','#E3B56C','#55303E','#2E2229','#E66A6A','#77646D')),
 'pink-day':(True,('#DE6E96','#3D2B33','#9A8790','#B97F2E','#F3D7E0','#F9ECF1','#C24D5C','#B3A3AC')),
}
THEME_ORDER=['mist-dark','mist-light','pink-night','pink-day']
def palette(name):
 if name=='light':name='mist-light'
 if name=='dark':name='mist-dark'
 light,c=THEMES.get(name,THEMES['mist-dark'])[0],THEMES.get(name,THEMES['mist-dark'])[1]
 a,t,m,y,bg,bar,red,d=c
 return Style.from_dict(dict(base=t,accent=a+' bold',soft=m,line=d,hot=y+' bold',warn=red,banner='bg:'+bar+' '+t,tag='bg:'+a+' '+('#ffffff' if light else '#102c32')+' bold',select='bg:'+bg+' '+a+' bold',muted='bg:'+bar+' '+m,code='bg:'+bar+' '+a,entry=t,placeholder=m,**{'text-area':t,'text-area.prompt':a,'text-area.placeholder':m,'selected-text':'bg:'+bg+' '+t}))
def width(s):return get_cwidth(s)
def clip(s,n):
 if n<=0:return ''
 if width(s)<=n:return s
 out='';w=0
 for ch in s:
  w+=width(ch)
  if w>=n:break
  out+=ch
 return out+'…'
def fit(s,n):
 v=clip(s,n);return v+' '*max(0,n-width(v))
def col_idx(s,c):
 w=0;idx=0
 for ch in s:
  cw=width(ch)
  if w+cw>c:break
  w+=cw;idx+=1
 return idx
def wrap(s,n):
 n=max(4,n)
 for ln in s.expandtabs(4).split('\n'):
  row=[];w=0
  for ch in ln:
   t=width(ch)
   if w+t>n:yield ''.join(row);row=[];w=0
   row.append(ch);w+=t
  yield ''.join(row)
def lines(rows):
 result=[]
 for row in rows:
  for style,val in row:result.append(('class:'+style,val))
  result.append(('','\n'))
 return result[:-1]
def start(client):
 UI(client).run()
def rle(s):
 out=[];i=0;n=len(s)
 while i<n:
  j=i+1
  while j<n and s[j]==s[i]:j+=1
  k=j-i
  out.append('!%d%s'%(k,s[i]) if k>3 else s[i]*k)
  i=j
 return ''.join(out)
def sixel_encode(im,colors=64):
 q=im.convert('RGB').quantize(colors=colors)
 pal=q.getpalette()[:colors*3]
 px=q.load();w,h=q.size
 out=['\x1bP0;1;0q"1;1;%d;%d'%(w,h)]
 n=len(pal)//3
 for i in range(n):
  r,g,b=pal[3*i:3*i+3]
  out.append('#%d;2;%d;%d;%d'%(i,r*100//255,g*100//255,b*100//255))
 for y0 in range(0,h,6):
  pages={}
  for dy in range(6):
   yy=y0+dy
   if yy>=h:break
   bit=1<<dy
   for x in range(w):
    c=px[x,yy]
    arr=pages.get(c)
    if arr is None:arr=pages[c]=[0]*w
    arr[x]|=bit
  for c,arr in pages.items():
   out.append('#%d'%c+rle(''.join(chr(63+v) for v in arr)));out.append('$')
  out.append('-')
 out.append('\x1b\\')
 return ''.join(out)
class UI:
 def __init__(self,client):
  sys.path.insert(0,str(client.code))
  import room
  self.lead=room.lead;self.leader=self.lead.current()
  self.room=room;self.group=True;self.acting=False;self.feed=[];self.room_on=False;self.room_at=0;self.room_busy=False;self.floor=int((client.base/'room-start').read_text()) if (client.base/'room-start').is_file() else 0
  self.topic=room.select_topic(client.initial_topic)
  self.drafts={};self.show_trace=True;self.more=80;self.initial_pick=client.choose_topic
  self.c=client;self.api=None;self.history=[];self.out=queue.Queue();self.page='';self.items=[];self.index=0;self.pick=0
  self.offset=0;self.saved_offset=0;self.pending=None;self.last='';self.last_poll=0;self.loading=False
  self.sel=None;self.drag=False;self.vtexts=[];self.sel_start=None;self.trace_open=False
  self.model='本机服务';self.health='连接中';self.load='';self.tickets='—';self.warn='';self.duty='';self.notice='';self.expire=0
  self.detail=None;self.generation=0;self.last_esc=0;self.theme=os.getenv('SA_THEME','mist-dark')
  if self.theme=='light':self.theme='mist-light'
  if self.theme=='dark' or self.theme not in THEMES:self.theme='mist-dark'
  self.kb=KeyBindings()
  self.input=TextArea(multiline=True,wrap_lines=True,height=Dimension(min=1,max=6,preferred=1),history=InMemoryHistory(),style='class:entry',
     prompt=[('class:accent',' ❯ ')],input_processors=[ConditionalProcessor(AfterInput(lambda:[('class:soft','本群共享前文 · @ 点名，不点名由 SuperAgent 回复' if self.group else '输入任务，或按 / 查看命令')]),Condition(lambda:not self.input.text))])
  self.input.window.get_line_prefix=lambda line,wrap_count:[('class:line','   ')] if line or wrap_count else []
  self.input.window.height=lambda:Dimension.exact(min(6,max(1,sum(max(1,math.ceil((width(l)+1)/max(5,self.w-4))) for l in self.input.text.split('\n')))))
  self.input.buffer.on_text_changed+=self.edit
  def pane(fn,height=None):
   return Window(FormattedTextControl(fn,show_cursor=False),height=height,wrap_lines=False,always_hide_cursor=True)
  self.body=pane(self.draw)
  self.menuwin=pane(self.commands,lambda:Dimension.exact(min(len(self.matches()),self.menu_limit)))
  self.edge_l=Window(FormattedTextControl(self.edge,show_cursor=False),width=1,wrap_lines=False,always_hide_cursor=True)
  self.edge_r=Window(FormattedTextControl(self.edge,show_cursor=False),width=1,wrap_lines=False,always_hide_cursor=True)
  inputrow=VSplit([self.edge_l,self.input,self.edge_r])
  frame=HSplit([pane(self.top,1),self.body,self.menuwin,pane(self.rule,1),inputrow,pane(self.bottom,1),pane(self.footer,1)])
  self.keys()
  self.styles={n:palette(n) for n in THEME_ORDER}
  self.app=Application(layout=Layout(frame,focused_element=self.input),key_bindings=self.kb,full_screen=True,style=DynamicStyle(lambda:self.styles[self.theme]),
    mouse_support=True,refresh_interval=.18,min_redraw_interval=.035,before_render=self.drain,color_depth=ColorDepth.DEPTH_24_BIT)
  self.app.ttimeoutlen=.055;self.app.timeoutlen=.28
 @property
 def w(self):return self.app.output.get_size().columns
 @property
 def h(self):return self.app.output.get_size().rows
 @property
 def menu_limit(self):return min(7,max(2,self.h//3))
 def clean(self,x):return self.c.sanitize(x).replace('\r','')
 def toast(self,x):self.notice=x;self.expire=time.monotonic()+4
 def edit(self,b):self.pick=0
 def matches(self):
  t=self.input.text
  if t.startswith('/leader ') and not self.page:
   prefix=t[8:].lstrip('@＠').lower()
   return [('leader @'+v,'指定全局群主','Tab') for k,v in self.lead.labels.items() if k.startswith(prefix)]
  if not self.page and t.startswith('/theme '):
   pref=t[7:].strip().lower()
   return [(n,'主题','Tab') for n in THEME_ORDER if n.startswith(pref)]
  if not self.page and t.startswith(('@','＠')) and not re.search(r'[\s，,:：]',t):
   a=t[1:].lower()
   return [('@'+n,v,'Tab') for n,v,k in self.room.targets if a in n.lower() or a in k or self.room.alias.get(a)==k]
  if self.page in ('resume','leader'):return []
  if not t.startswith('/') or ' ' in t or '\n' in t or t.startswith('//'):return []
  return [m for m in menu if m[0].startswith(t[1:].lower()) or t[1:] in m[1]]
 def commands(self):
  opts=self.matches();rows=[];n=self.menu_limit
  start=max(0,self.pick-n+1)
  for i,(k,v,key) in enumerate(opts[start:start+n],start):
   text=('  › ' if self.pick==i else '    ')+fit(k if k.startswith('@') else '/'+k,16)+fit(v,max(6,self.w-32))+key
   rows.append([('select' if self.pick==i else 'soft',fit(text,self.w))])
  return lines(rows)
 def top(self):
  label=' ◆ SuperAgent ';left='  '+(titles.get(self.page) or (('群聊 / '+self.topic['title']) if self.group else '主会话'))
  state='● '+self.health+'  '
  if self.group:state=('● 转发在线  ' if self.room_on else '○ 转发离线  ')
  elif self.w>72:state=self.model+'    '+state
  if self.w>=92:state=(('群主 @'+self.lead.labels[self.leader]+('' if self.leader=='superagent' else ' · 默认 SuperAgent')) if self.group else self.load)+'    '+state
  return lines([[('tag',label),('banner',fit(left,max(1,self.w-width(label+state)))),('muted',state)]])
 def rule_text(self):
  label=''
  if self.pending and not self.page and not self.group:
   spin='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'[int(time.monotonic()*7)%10]
   label=' '+spin+' '+self.pending['phase']+f"  {int(time.monotonic()-self.pending['start'])}s  ·  Esc 停止等待 "
  elif self.group and not self.page and self.room_on and any(x['state'] in ('pending','running') for x in self.feed):
   x=next(x for x in self.feed if x['state'] in ('pending','running'))
   sec=int(time.time()-(x['started'] or x['ts']))
   spin='⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'[int(time.monotonic()*7)%10]
   label=' '+spin+' '+self.room.names.get(x['target'],x['target'])+'  ·  '+('排队中' if x['state']=='pending' else '生成中')+'  ·  '+str(max(0,sec))+'s '
  elif self.offset and not self.page:label=' ↑ 向上浏览  ·  Ctrl+End 回到底部 '
  elif self.page:label=' Esc 返回对话 '
  return label
 def rule(self):
  label=self.rule_text();inner=max(0,self.w-2)
  if label and inner>3:
   lab=' '+clip(label,max(0,inner-3))+' '
   rest=max(0,inner-1-width(lab))
   return lines([[('line','╭─'),('hot',lab),('line','─'*rest+'╮')]])
  return lines([[('line','╭'+'─'*inner+'╮')]])
 def edge(self):
  try:n=max(1,int(self.input.window.height().preferred))
  except Exception:n=1
  return lines([[('line','│')] for _ in range(n)])
 def bottom(self):return [('class:line','╰'+'─'*max(0,self.w-2)+'╯')]
 def footer(self):
  if self.notice and time.monotonic()<self.expire:return [('class:hot',clip(' '+self.notice,self.w))]
  t=' ↑↓ 选择   Tab 补全   Enter 打开   Esc 收起' if self.matches() else ' / 命令   Alt+Enter 换行   PgUp/Dn 滚动   F1 帮助'
  if self.page in ('tickets','inbox','handoff','history','resume','leader') and self.detail is None and not self.matches():t=' ↑↓ 选择   Enter 恢复会话   Esc 返回' if self.page=='resume' else ' ↑↓ 选择   Enter 查看   Esc 返回'
  if self.w<55:t=' / 命令   F1 帮助   Ctrl+D 退出'
  if self.page=='leader':t=' ↑↓ 选择   Enter 指定全局群主   Esc 取消'
  if self.group and not self.page and not self.matches():t=' @ 成员  / 命令  Ctrl+R 恢复  Ctrl+O 调用  F7 主会话' if self.w>=61 else ' @ 成员  / 命令  F7 切换'
  r='  '+(('群主 · '+self.lead.labels[self.leader]) if self.group else self.duty or '副群主')+'  ·  3091  '
  return lines([[('soft',fit(t,self.w-width(r) if self.w>62 else self.w)),('accent',r if self.w>62 else '')]])
 def welcome(self):
  w=self.w;rows=[[]];wide=w>=80
  logo=['    ▄████▄    ','  ▄██▀  ▀██▄  ',' ██▀  ◆   ▀██ ','  ▀██▄  ▄██▀  ','    ▀████▀    ']
  labels=['','SuperAgent','本机工作台  /  CLI 2.0',self.model,'']
  tips=['  常用操作','  /tickets   查看 '+str(self.tickets)+' 张未关闭工单','  /inbox     查收群组请求','  /quota     查看模型用量','  /duty      查看代管状态']
  if w>=47:
   for i in range(5):
    row=[('accent' if i!=2 else 'hot',logo[i]),('accent' if i==1 else 'soft',fit(labels[i],29 if wide else w-16))]
    if wide:row.extend([('line','│'),('hot' if i==0 else 'base',clip(tips[i],w-45))])
    rows.append(row)
  else:rows.append([('accent','  ◆ SuperAgent  /  CLI 2.0')])
  rows+=[[],[('base',clip('  直接输入消息开始对话，按 / 浏览命令。',w-1))],[('soft',clip('  共享主会话 · 记录会保留，发送可能消耗模型额度。',w-1))]]
  if not wide:rows+=[[],[('soft',clip('  F2 工单   F3 收件箱   F4 额度',w-1))]]
  if self.warn:rows+=[[],[('hot',clip('  '+self.warn,w-1))]]
  if self.group:
   rows+=[[],[('accent','  ◆  AI 群聊'),('soft',clip('    SuperAgent 转发  /  本机共享',w-16))],[],
    [('hot','  @codex        '),('base',clip('共享群上下文',w-17))],
    [('accent','  @SuperAgent   '),('base',clip('默认回复',w-17))],
    [('base','  @Qoder        '),('soft',clip('Qwen3.8-Flash',w-17))],
    [('base','  @Ollama       '),('soft',clip('本地 Qwen3 8B',w-17))],[],
    [('soft',clip('  点名成员会收到本群近期公开发言。未点名由 SuperAgent 回复。',w-1))]]
  if self.group:rows.append([('soft',clip('  /new 新建    /resume 恢复    /context 共享前文    /trace 调用提示',w-1))])
  return rows
 def room_rows(self):
  shown=[r for r in self.feed if r['id']>self.floor]
  if not shown:return self.welcome()
  key=(self.leader,self.topic['id'],self.show_trace,self.trace_open,self.w,shown[-1]['id'],tuple((r['state'],r['trace']) for r in shown),self.floor)
  if getattr(self,'render_key',None)==key:return self.render_rows
  rows=[[]];names=self.room.names
  for r in shown:
   who=r['author'];name=names.get(who,who)
   when=datetime.datetime.fromtimestamp(r['ts']).strftime('%H:%M')
   role={'user':'你','system':'转发中心'}.get(who,self.lead.role(who,self.leader))
   dst=names.get(r['target'],r['target'])
   tag=('  →  @'+dst) if who=='user' else ('  ↳ #'+str(r['parent']) if r['parent'] else '')
   status={'running':'回复中','pending':'排队中','failed':'失败','expired':'已过期','interrupted':'已中断'}.get(r['state'],'')
   head=('SuperAgent' if who=='system' else name)+(' · '+role if who!='user' else '')+tag
   color='hot' if who in ('user',self.leader) else 'warn' if r['state']=='failed' else 'accent'
   right=(status+'  ' if status else '')+when
   rw=width(right)
   head_w=min(width('  '+head),max(4,self.w-rw-5))
   pad=max(1,self.w-4-head_w-rw)
   rows.append([(color,fit('  '+head,head_w)),('soft',' '*pad+right)])
   rows.extend(self.message('',r['body'])[1:])
   if self.show_trace and r['trace']:
    rows.pop()
    tl=self.trace_rows(r['trace'])
    tail=''
    if r['elapsed'] is not None:tail+=f"   ·   {r['elapsed']:.1f}s"
    if r['state']=='failed':tail+='   ·   未完成'
    if tl and tail:tl[0]+=tail
    for ln in tl:rows.extend([[('soft',part)] for part in wrap(ln,self.w-3)])
    rows.append([])
  self.render_key=key;self.render_rows=rows
  return rows
 def ai_task_lines(self):
  stmap={'pending':'排队中','running':'进行中','done':'完成','failed':'失败','expired':'已过期','interrupted':'已中断','posted':'已发'}
  names=self.room.names;out=[];seen=set();sysn=0
  for m in reversed(self.feed):
   t=m.get('target') or ''
   b=str(m.get('body') or '').split('\n')[0].strip()
   if not t and m.get('author')=='system' and b.startswith(('调度：','调用：')):
    if sysn>=3:continue
    sysn+=1
    label,rest=('派单',b[3:]) if b.startswith('调度：') else ('调用',b[3:])
    head,task=(rest.split('· 任务：',1)+[''])[:2]
    out.append(label+'：'+head.strip()+' · 任务：'+re.sub(r'\s+',' ',task).strip()[:36])
    continue
   if not t or t=='user' or t in seen:continue
   seen.add(t)
   st=stmap.get(m['state'],m['state'])
   ex=f"  {m['elapsed']:.1f}s" if m.get('elapsed') is not None and m['state'] in ('done','failed') else ''
   task=re.sub(r'\s+',' ',b)[:40]
   out.append('@'+names.get(t,t)+' · 任务：'+task+' · '+st+ex)
   if len(out)>=5:break
  return out
 def trace_rows(self,trace):
  ls=[l for l in self.clean(trace).split('\n') if l.strip()]
  if not ls:return []
  out=['    ↳  '+ls[0]]
  out+=['       '+c for c in self.ai_task_lines()]
  return out
 def inline(self,s,style='base'):
  out=[];i=0
  for m in re.finditer(r'`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\)',s):
   if m.start()>i:out.append((style,s[i:m.start()]))
   t=m.group(0)
   if t.startswith('`'):out.append(('code',t[1:-1]))
   elif t.startswith('**'):out.append(('hot',t[2:-2]))
   else:
    mm=re.match(r'\[([^\]]+)\]\(([^)]+)\)',t);out.append(('accent',mm.group(1)));out.append(('soft',' ('+mm.group(2)+')'))
   i=m.end()
  if i<len(s):out.append((style,s[i:]))
  return out or [(style,'')]
 def message(self,head,text,style='accent'):
  rows=[[('line','  ─ '), (style,head)]];code=False
  for ln in self.clean(text).split('\n'):
   if ln.strip().startswith(chr(96)*3):
    code=not code
    if code:rows.append([('soft','    '+(ln.strip()[3:] or 'code'))])
    continue
   if not code and width(ln)<=max(20,self.w-8):
    st='hot' if ln.lstrip().startswith('#') else 'base'
    rows.append([(st,'    ')]+self.inline(ln,st));continue
   for part in wrap(ln,self.w-8):
    if code:rows.append([('line','  │ '),('code',fit(part,self.w-7))])
    else:rows.append([('hot' if part.startswith('#') else 'base','    '+part)])
  return rows+[[]]
 def last_reply(self):
  if self.group:
   for r in reversed(self.feed):
    if r.get('author') in ('user','system'):continue
    if r.get('body'):return r['body']
  else:
   for k,b in reversed(self.history):
    if k!='你' and b:return b
  return ''
 def osc52(self,text):
  import base64
  sys.stdout.write('\x1b]52;c;'+base64.b64encode(text.encode('utf-8')).decode()+'\x07');sys.stdout.flush()
 def sel_text(self):
  if not self.sel:return ''
  (r1,c1),(r2,c2)=sorted(self.sel)
  base=getattr(self,'view_start',0);out=[]
  for i in range(r1,r2+1):
   vi=i-base
   if vi<0 or vi>=len(self.vtexts):continue
   line=self.vtexts[vi]
   a=col_idx(line,c1) if i==r1 else 0
   b=col_idx(line,c2) if i==r2 else len(line)
   out.append(line[a:b])
  return '\n'.join(out).rstrip()
 def selview(self,rows):
  self.vtexts=[''.join(t for _,t in r) for r in rows]
  if not self.sel:return rows
  (r1,c1),(r2,c2)=sorted(self.sel)
  base=getattr(self,'view_start',0);out=[]
  for i,row in enumerate(rows):
   ai=base+i
   if ai<r1 or ai>r2:out.append(row);continue
   full=''.join(t for _,t in row)
   i1=col_idx(full,c1) if ai==r1 else 0
   i2=col_idx(full,c2) if ai==r2 else len(full)
   segs=[];pos=0
   for st,t in row:
    a=max(pos,i1);b=min(pos+len(t),i2)
    if a>pos:segs.append((st,t[:a-pos]))
    if b>a:segs.append(('select',t[a-pos:b-pos]))
    if b<pos+len(t):segs.append((st,t[b-pos:]))
    pos+=len(t)
   out.append(segs or row)
  return out
 def sixel_view(self,path):
  import glob,tempfile,subprocess
  for d in glob.glob(os.path.expanduser('~/.local/lib/python3.*/site-packages')):
   if d not in sys.path:sys.path.insert(0,d)
  from PIL import Image
  pth=Path(path).expanduser()
  src=pth
  if pth.suffix.lower()=='.pdf':
   tmp=tempfile.mkdtemp()
   subprocess.run(['pdftoppm','-png','-r','120','-f','1','-l','1',str(pth),str(Path(tmp)/'p')],check=True,timeout=60)
   found=sorted(Path(tmp).glob('*.png'))
   if not found:raise ValueError('PDF 转换失败')
   src=found[0]
  Image.MAX_IMAGE_PIXELS=40_000_000
  try:im=Image.open(src)
  except Image.DecompressionBombError:raise ValueError('图片分辨率过大，已拒绝')
  im=im.convert('RGB')
  maxw=max(160,self.w*8);maxh=max(160,(self.h-2)*16)
  im.thumbnail((maxw,maxh))
  sys.stdout.write('\x1b[2J\x1b[H'+sixel_encode(im)+'\x1b[0m\n');sys.stdout.flush()
  try:input('按 Enter 返回…')
  except EOFError:pass
 def load_image_rows(self,path):
  import glob
  for d in glob.glob(os.path.expanduser('~/.local/lib/python3.*/site-packages')):
   if d not in sys.path:sys.path.insert(0,d)
  from PIL import Image
  import tempfile,subprocess
  pth=Path(path).expanduser()
  src=pth
  if pth.suffix.lower()=='.pdf':
   tmp=tempfile.mkdtemp()
   subprocess.run(['pdftoppm','-png','-r','70','-f','1','-l','1',str(pth),str(Path(tmp)/'p')],check=True,timeout=60)
   found=sorted(Path(tmp).glob('*.png'))
   if not found:raise ValueError('PDF 转换失败')
   src=found[0]
  im=Image.open(src).convert('RGB')
  tw=max(8,self.w-2)
  th=max(2,int(tw*im.height/max(1,im.width)/2)*2)
  im=im.resize((tw,th))
  px=im.load();out=[]
  for y in range(0,im.height,2):
   row=[]
   for x in range(im.width):
    r1,g1,b1=px[x,y];r2,g2,b2=px[x,y+1]
    row.append((f'fg:#{r1:02x}{g1:02x}{b1:02x} bg:#{r2:02x}{g2:02x}{b2:02x}','▀'))
   out.append(row)
  return out
 def draw(self):
  n=max(1,self.h-4-self.input.window.height().preferred-min(len(self.matches()),self.menu_limit))
  if self.page and self.detail is None:
   self.view_start=0;rows=self.page_rows(n)
  else:
   if self.detail is not None:rows=self.detail_rows()
   elif self.group:rows=self.room_rows()
   else:
    rows=self.welcome() if not self.history else [[]]
    for k,body in self.history[-80:]:
     if k=='trace':
      continue
     else:rows+=self.message(k,body,'hot' if k=='你' else 'warn' if k=='提示' else 'accent')
    if self.pending and self.pending.get('partial'):rows+=self.message('SuperAgent',self.pending['partial'])
   self.offset=min(self.offset,max(0,len(rows)-n))
   start=max(0,len(rows)-n-self.offset);self.view_start=start;rows=rows[start:start+n]
  return lines(self.selview(rows))
 def detail_rows(self):
  return [[]]+self.message(self.detail[0],self.detail[1])
 def page_rows(self,n):
  if self.page=='img':
   lines_=getattr(self,'img_rows',[])
   self.offset=min(self.offset,max(0,len(lines_)-n+1))
   return lines_[self.offset:self.offset+n]
  rows=[[],[('accent','  '+titles[self.page]),('soft','   '+str(len(self.items))+' 项' if self.page in ('tickets','inbox','handoff','history','resume','leader') else '')],[]]
  if self.loading:return rows+[[('soft','  正在读取…')]]
  if not self.items:return rows+[[('soft','  暂无记录')]]
  if self.page in ('tickets','inbox','handoff','history','resume','leader'):
   cap=max(1,n-4);self.index=min(self.index,len(self.items)-1)
   start=max(0,min(self.index-cap//2,len(self.items)-cap))
   for i,(label,payload) in enumerate(self.items[start:start+cap],start):
    rows.append([('select' if i==self.index else 'base',fit(('  › ' if i==self.index else '    ')+label,self.w))])
   return rows
  for k,v in self.items:
   for j,part in enumerate(wrap(v,max(6,self.w-23))):
    rows.append([('accent','  '+fit(k if j==0 else '',18)),('base',part)])
  self.offset=min(self.offset,max(0,len(rows)-n))
  return rows[self.offset:self.offset+n]

 def fetch(self,key,arg):
  if key=='ai':
   import shlex,ai_manage
   return ai_manage.run(shlex.split(arg))
  c=self.c;a=self.api
  if key=='leader':return self.lead.choices()
  if key=='context':
   entries=self.room.public_context(self.topic['id'])
   rows=[('当前群聊',self.clean(self.topic['title'])),('共享范围',f'最近 {len(entries)} 条公开消息，按发送顺序。点名时仅发给接收者。')]
   for item in entries:
    who='你' if item['from']=='user' else item['from']
    prefix=('#'+str(item['id'])+' '+who)
    meta=('→ @'+item['to']+'  ' if item.get('to') and item['to']!='user' else '')+('↳ #'+str(item['reply_to'])+'  ' if item.get('reply_to') else '')
    rows.append((prefix,meta+self.clean(item['text'])))
   return rows
  if key=='resume':
   data=self.room.sessions()
   def label(r):
    stamp=datetime.datetime.fromtimestamp(r['recent']).strftime('%m-%d %H:%M') if r['recent'] else '主会话'
    return ('● ' if self.topic['id']==r['id'] else '  ')+fit(r['id'],12)+fit(stamp,14)+self.clean(r['title'])
   return [(label(v),v['id']) for v in data]
  if key=='members':return [('@'+n,v) for n,v,_ in self.room.targets]+[('其他群成员','通过群工具发言 · 不自动唤醒其他客户端'),('说明','@ 选择回复人，同群共享前文。/context 查看共享范围。')]
  if key=='help':return [('/'+k,v+('   '+shortcut if shortcut else '')) for k,v,shortcut in menu]+[('Alt+Enter','换行 · Ctrl+J 也可用'),('↑ / ↓','本次输入历史'),('Ctrl+C','清空输入或停止等待，不取消远端任务'),('Ctrl+D','空输入时退出'),('//','发送以 / 开头的正文')]
  if key=='history':
   page=a.page();rows=[]
   for ev in self.c.events(page):
    if ev.get('type')!='user/message':continue
    d=ev.get('data') or {};rid=(d.get('source') or {}).get('rpcId','')
    if not re.fullmatch('cli-[0-9a-f]{32}',rid) or not (self.c.home/'.local/state/superagent-cli'/rid).is_file():continue
    content=d.get('content',[])
    text=' '.join(z.get('text','') for z in content if isinstance(z,dict) and z.get('type')=='text') if isinstance(content,list) else str(content)
    if text.startswith('[本机终端'):text=text.partition('\n')[2]
    if text.startswith('下面是当前群聊里最近的公开发言') and '\n当前用户消息（给 superagent）：\n' in text:text=text.split('\n当前用户消息（给 superagent）：\n',1)[1]
    state,answer=self.c.turn(page,rid)
    ts=datetime.datetime.fromtimestamp(ev['time']/1000).strftime('%m-%d %H:%M')
    rows.append((ts+'   '+self.clean(text).replace('\n',' ')[:100],('终端对话 · '+ts,text+'\n\nSuperAgent\n'+(answer or state)+'\n\n'+rid)))
   return rows[::-1]
  if key=='tickets':
   rows=[]
   for state in (['open','ended'] if arg=='all' else ['open']):
    off=0
    while True:
     result=a.api(f'tickets?state={state}&offset={off}')
     for x in result['items']:
      fields=[x['title'],x['id'],x['updatedAt'],x.get('summary') or '暂无报告']
      label=fit({'person':'待处理','working':'进行中','ended':'已结束','idle':'等待'}.get(x['stage'],x['stage']),11)+x['id'][:9]+'  '+x['title']
      rows.append((self.clean(label).replace('\n',' '),('工单详情','\n\n'.join(map(str,fields)))))
     off=result.get('next_offset')
     if off is None or not result['items']:break
   return rows
  if key=='status':
   body=io.StringIO();a.state=a.api('state')
   with contextlib.redirect_stdout(body):c.status(a)
   return [(v.partition(' ')[0],v.partition(' ')[2]) for v in body.getvalue().splitlines()]
  if key=='quota':
   q=json.loads((c.base/'quota.json').read_text());r=[]
   for k,v in q['usage'].items():
    if k=='qoder':text=f"近七天已记录 {v['recordedBillableCredits7d']:.3f} Credits · 每周配额 {v['weeklyPlanCredits']}"
    elif k=='ollama':text='本地推理'
    elif v.get('windowsMinutes'):
     for t,x in sorted(v['windowsMinutes'].items(),key=lambda f:int(f[0])):
      pct=float(x['usedPercent']);count=min(18,max(0,round(pct*.18)))
      label='本周' if t=='10080' else str(int(t)//60)+' 小时'
      graph='━'*count+'┄'*(18-count)+'  ' if self.w>67 else ''
      r.append((k,fit(label,8)+graph+f'{pct:g}% 已用'))
     continue
    else:text=f"今日记录 {v['loggedTokensToday']:,} Tokens · 余额未知"
    r.append((k,text))
   return r+[('采样时间',str(q['asOf'])),('说明','本机采样，可能共享账号。实际余额以服务商为准。')]
  if key=='duty':
   import duty
   return [(x['task'] or x['client'],x['note']) for x in duty.roster()] or [('待命','当前没有代管任务')]
  if key in ('inbox','handoff'):
   import group as g
   if key=='inbox':
    data=g.handle('superagent','inbox',{'all':True})
    return [(fit(x['state'],11)+x['id']+'  '+x['sender']+' → '+x['target']+'  '+x['task'],x['id']) for x in data]
   return [(fit(x['state'],11)+x['owner']+'  '+x['id'],x['id']) for x in g.h.call('list',{'all':arg=='all'})]
  raise self.c.Problem('未知指令')
 def describe(self,key,arg):
  if key=='show':
   body=io.StringIO()
   with contextlib.redirect_stdout(body):self.c.run(self.api,key,arg,0)
   return ('工单详情',body.getvalue())
  import group as g
  x=g.handle('superagent','inbox',{'id':arg}) if key=='inbox' else g.h.call('read',{'id':arg})
  labels={'body':'任务','plan':'方案','approval':'审核','reply':'回复','goal':'目标','progress':'进展','evidence':'证据','next':'下一步'}
  return (titles[key]+'  '+arg,'\n\n'.join(labels[k]+'\n'+str(x[k]) for k in labels if x.get(k)) or '尚无正文')
 def async_do(self,name,fn,*args):
  def worker():
   try:v=fn(*args)
   except Exception as e:v=e
   self.out.put((name,v));self.app.invalidate()
  threading.Thread(target=worker,daemon=True).start()
 def refresh(self):
  a=self.api or self.c.Agent();state=a.api('state');load=state['load']
  model=self.model if self.api else (a.api('models').get('default') or {}).get('model','未知模型')
  count=a.api('tickets')['total']
  flags=[]
  if not self.c.active(9400):flags.append('QQ 桥未连接')
  if 'could not watch' in str(state['health'].get('weixin')):flags.append('微信监听异常')
  if state['health'].get('github',{}).get('state')=='error':flags.append('GitHub 异常')
  import duty
  return a,model,count,load,' · '.join(flags),len(duty.roster())
 def drain(self,app):
  now=time.monotonic()
  if self.group and not self.room_busy and now-self.room_at>.8:
   self.room_busy=True;self.room_at=now;self.async_do('feed',self.room.snapshot,0,self.more,self.topic['id'])
  if self.last_poll+25<now:
   self.last_poll=now;self.async_do('poll',self.refresh)
  while not self.out.empty():
   name,value=self.out.get()
   err=isinstance(value,Exception)
   if err:info=self.clean(value) if isinstance(value,(self.c.Problem,ValueError)) else '连接或数据异常 · '+type(value).__name__+' · /reconnect 重连'
   if name=='feed':
    self.room_busy=False
    if err:self.room_on=False;continue
    if value['topic']!=self.topic['id']:continue
    old_last=self.feed[-1]['id'] if self.feed else 0
    self.leader=value['leader'];self.acting=value['acting'];self.room_on=value['online'];self.feed=value['messages']
   elif name=='poll':
    if err:self.api=None;self.health='离线';self.warn=info;continue
    self.api,self.model,self.tickets,load,self.warn,d=value
    self.load=f"执行 {load['running']}/{load['maxWorkers']}  排队 {load['queued']}"
    self.health='已连接';self.duty=f'代管 {d}' if d else '副群主'
   elif isinstance(name,int):
    if name!=self.generation:continue
    self.loading=False
    if err:self.detail=('提示',info)
    elif isinstance(value,tuple):self.detail=value
    else:self.items=value
    if self.detail:self.offset=10**7
   elif self.pending and name==self.pending['stop']:
    p=self.pending
    if err:
     self.history.append(('提示',info+'  ·  /reply 查询最近回复'));self.pending=None
    elif value is not None:
     state,text=value
     if state=='trace':p['trace']=text;continue
     if state in ('waiting','running'):
      p['phase']='已提交，等待回复' if state=='waiting' else '正在处理'
      p['partial']=text
     else:
      if p.get('trace'):self.history.append(('trace',p['trace']+f" · {time.monotonic()-p['start']:.1f}s"))
      if text:self.history.append(('SuperAgent',text))
      if state!='completed' or not text:self.history.append(('提示','本轮状态 '+state+' · /status 查看服务'))
      self.pending=None
 def query(self,text,reply=False):
  if self.pending:self.toast('仍在等待回复 · Esc 可停止等待');return
  if not self.api:self.toast('尚未连接 · /reconnect');return
  self.close();self.offset=0;stop=threading.Event();api=self.api
  self.pending={'stop':stop,'phase':'正在提交','start':time.monotonic()}
  if not reply:self.history.append(('你',text))
  def work():
   rid=(text or self.c.latest()) if reply else self.c.submit(api,text,True)
   if not re.fullmatch('cli-[0-9a-f]{32}',rid):raise self.c.Problem('请求编号格式错误')
   api.trace=lambda info:self.out.put((stop,('trace',info)))
   self.c.wait(api,rid,180,lambda s,t:self.out.put((stop,(s,t))),stop)
  self.async_do(stop,work)
 def stop(self):
  if self.pending:
   self.pending['stop'].set();self.pending=None;self.history.append(('提示','已停止本地等待，远端任务未撤回。用 /reply 查询。'))
 def close(self):
  self.generation+=1;self.page='';self.items=[];self.detail=None;self.index=0;self.loading=False;self.offset=0
 def activate(self,topic):
  self.drafts[self.topic['id'] if self.group else 'direct']=self.input.text
  if self.group and self.topic['id']!=topic['id']:
   try:self.room.delete_topic(self.topic['id'])
   except Exception:pass
  self.close();self.group=True;self.feed=[];self.topic=topic;self.more=80
  draft=self.drafts.get(topic['id'],'')
  self.input.buffer.document=Document(draft,len(draft))
  self.floor=int((self.c.base/'room-start').read_text()) if (self.c.base/'room-start').exists() else 0
  self.room_at=0;self.toast('当前会话  '+self.clean(topic['title'])+'  ·  '+topic['id'])
 def open(self,k,arg=''):
  if k=='leader' and arg:
   try:
    message=self.lead.change(arg);self.leader=self.lead.current()
    self.close();self.room_at=0;self.toast(message)
   except ValueError as e:self.toast(str(e))
   return
  if k=='trace':
   self.show_trace=not self.show_trace;self.toast('调用提示已开启' if self.show_trace else '调用提示已隐藏');return
  if k=='remember':
   if not arg.strip():self.toast('用法：/remember <简短事实>');return
   try:self.room.add_memory('user',arg);self.toast('已写入共享记忆 · 所有对话可见')
   except ValueError as e:self.toast(self.clean(str(e)))
   return
  if k=='memory':
   try:
    b=self.room.memory_block(20,2000)
    self.toast('共享记忆 · '+(b.replace('\n',' ｜ ')[:110] if b else '（空）'))
   except Exception as e:self.toast(self.clean(str(e)))
   return
  if k=='rename':
   if not self.group:self.toast('只在群聊会话里可用')
   elif not arg.strip():self.toast('用法：/rename <新名字>')
   else:
    try:
     t=self.room.rename_topic(self.topic['id'],arg);self.topic=t;self.toast('已改名：'+self.clean(t['title']))
    except ValueError as e:self.toast(self.clean(str(e)))
   return
  if k=='new' or k=='resume' and arg:
   try:self.activate(self.room.new_topic(arg) if k=='new' else self.room.select_topic(arg))
   except ValueError as e:self.toast(self.clean(e))
   return
  if k in ('group','main'):
   self.drafts[self.topic['id'] if self.group else 'direct']=self.input.text
   self.close();self.group=k=='group'
   draft=self.drafts.get(self.topic['id'] if self.group else 'direct','')
   self.input.buffer.document=Document(draft,len(draft));return
  if k=='exit':self.app.exit();return
  if k=='theme':
   if arg:
    t=arg.strip().lstrip('/').lower()
    if t in THEMES:self.theme=t;self.toast('主题 '+t)
    else:self.toast('主题可选：'+' / '.join(THEME_ORDER))
   else:
    i=THEME_ORDER.index(self.theme) if self.theme in THEME_ORDER else 0
    self.theme=THEME_ORDER[(i+1)%len(THEME_ORDER)];self.toast('主题 '+self.theme+' · /theme <名字> 直选')
   return
  if k=='clear':
   if self.group:self.floor=self.feed[-1]['id'] if self.feed else self.floor
   else:self.history=[]
   self.close();return
  if k=='reconnect':self.api=None;self.health='连接中';self.last_poll=-100;self.close();return
  if k=='reply':self.group=False;self.query(arg,True);return
  if k=='img':
   if not arg:self.input.text='/img ';self.input.buffer.cursor_position=5;return
   run_in_terminal(lambda:self.sixel_view(arg))
   return
  if k=='show' and not arg:self.input.text='/show ';self.input.buffer.cursor_position=6;return
  if k not in titles:self.toast('未知命令 · /help');return
  self.close();self.page=k;self.loading=True
  if k in ('status','tickets','show','history') and not self.api:self.detail=('未连接','用 /reconnect 重连或在终端执行 superagent start');self.loading=False;return
  self.async_do(self.generation,self.describe if k=='show' or (k in ('inbox','handoff') and arg and arg!='all') else self.fetch,k,arg)
 def enter(self):
  b=self.input.buffer;s=b.text.strip()
  if self.page=='leader' and not self.items:return
  if self.page in ('resume','leader') and self.items:
   self.open(self.page,self.items[self.index][1]);return
  if not s or (self.page and not s.startswith('/')):
   if self.page in ('tickets','inbox','handoff','history','resume','leader') and self.items and self.detail is None:
    x=self.items[self.index][1]
    if self.page in ('resume','leader'):self.open(self.page,x);return
    if isinstance(x,tuple):self.detail=x;self.offset=10**7
    else:self.loading=True;self.async_do(self.generation,self.describe,self.page,x)
   return
  if s.startswith(('@','＠')) and self.matches():
   t=self.matches()[self.pick][0]+' ';b.document=Document(t,len(t));return
  if s.startswith('/') and not s.startswith('//'):
   k,_,arg=s[1:].partition(' ');opts=self.matches()
   if opts and k=='leader' and ' ' in s:
    if not arg.strip() or not any(arg.strip().lstrip('@＠').lower()==x for x in self.lead.labels):
     t='/'+opts[self.pick][0];b.document=Document(t,len(t));return
   elif opts:k=opts[self.pick][0]
   if k not in titles:self.toast('未知命令 · /help');return
   b.reset(append_to_history=k!='ai');self.open(k,arg.strip());return
  if self.group or s.startswith(('@','＠')):
   try:
    target,text=self.room.parse(s[1:] if s.startswith('//') else s)
    self.room.post('user',text,target,self.topic['id'])
   except (ValueError,RuntimeError) as e:self.toast(self.clean(e));return
   except Exception:self.toast('转发服务忙，未确认提交，请查群聊');return
   self.close();self.group=True;self.room_at=0;b.reset(append_to_history=True);return
  if self.pending or not self.api:self.toast('请等当前回复完成或重新连接，输入已保留');return
  b.reset(append_to_history=True);self.query(s[1:] if s.startswith('//') else s)
 def keys(self):
  bind=self.kb.add
  @bind('enter')
  def enter(e):self.enter()
  @bind('escape','enter')
  @bind('c-j')
  def newline(e):self.input.buffer.insert_text('\n')
  @bind('tab')
  def complete(e):
   m=self.matches()
   if m:
    key=m[self.pick][0];t=(key if key.startswith('@') else '/'+key)+' ';self.input.buffer.document=Document(t,len(t))
   else:self.input.buffer.insert_text('  ')
  @bind('up')
  @bind('down')
  def arrow(e):
   delta=1 if e.key_sequence[-1].key=='down' else -1
   m=self.matches()
   if m:self.pick=(self.pick+delta)%len(m)
   elif self.page and not self.detail:
    if self.page in ('tickets','inbox','handoff','history','resume','leader'):self.index=max(0,min(len(self.items)-1,self.index+delta))
    else:self.offset=max(0,self.offset+delta)
   elif not self.input.text:
    if delta<0 and self.group and self.more<1000 and len(self.feed)>=self.more:
     self.more+=80;self.room_at=0
    self.offset=max(0,self.offset-delta)
   elif delta>0:self.input.buffer.auto_down()
   else:self.input.buffer.auto_up()
  @bind('c-p')
  @bind('c-n')
  def hist(e):
   delta=1 if e.key_sequence[-1].key=='c-n' else -1
   m=self.matches()
   if m:self.pick=(self.pick+delta)%len(m)
   elif delta>0:self.input.buffer.auto_down()
   else:self.input.buffer.auto_up()
  @bind('<scroll-up>')
  @bind('<scroll-down>')
  def wheel(e):
   d=(1 if e.key_sequence[-1].key=='<scroll-up>' else -1)*3
   if self.page and self.detail is None:
    if self.page in ('tickets','inbox','handoff','history','resume','leader'):self.index=max(0,min(len(self.items)-1,self.index-d))
    else:self.offset=max(0,self.offset+d)
   else:
    if self.group and d>0 and self.more<1000 and len(self.feed)>=self.more:
     self.more+=80;self.room_at=0
    self.offset=max(0,self.offset+d)
  @bind('<vt100-mouse-event>')
  def vtmouse(e):
   d=getattr(e,'data','') or ''
   if '<' not in d:return
   try:
    body=d.split('<',1)[1];parts=body.split(';')
    code=int(parts[0]);x=int(parts[1]);y=int(parts[2][:-1]);final=d[-1]
   except Exception:return
   if code&64:
    d3=3 if (code&1)==0 else -3
    if self.page and self.detail is None:
     if self.page in ('tickets','inbox','handoff','history','resume','leader'):self.index=max(0,min(len(self.items)-1,self.index-d3))
     else:self.offset=max(0,self.offset+d3)
    else:
     if self.group and d3>0 and self.more<1000 and len(self.feed)>=self.more:
      self.more+=80;self.room_at=0
     self.offset=max(0,self.offset+d3)
    return
   if code&3==2 and final=='M':
    text=self.sel_text()
    if text:
     self.osc52(text);self.toast('已复制选中内容到剪贴板 · '+str(len(text))+' 字')
    else:self.toast('没有选中内容')
    return
   if code&3!=0:return
   row=y-2;col=x-1
   if row<0 or not self.vtexts:return
   row=getattr(self,'view_start',0)+min(row,len(self.vtexts)-1)
   if final=='M' and not code&32:
    self.sel=None;self.sel_start=(row,col);self.drag=True
   elif final=='M' and code&32 and self.drag:
    sr,sc=self.sel_start
    a=(sr,sc);b=(row,col)
    if (sr,sc)!=(row,col):self.sel=(min(a,b),max(a,b))
   elif final=='m' and self.drag:
    self.drag=False
  @bind('pageup')
  @bind('pagedown')
  def scroll(e):
   d=(1 if e.key_sequence[-1].key=='pageup' else -1)*max(2,self.h-9)
   if self.page and self.detail is None:
    if self.page in ('tickets','inbox','handoff','history','resume','leader'):self.index=max(0,min(len(self.items)-1,self.index-d))
    else:self.offset=max(0,self.offset-d)
   else:
    if self.group and d>0 and self.more<1000 and len(self.feed)>=self.more:
     self.more+=80;self.room_at=0
    self.offset=max(0,self.offset+d)
  @bind('c-end')
  def end(e):self.offset=0
  @bind('escape')
  def back(e):
   if self.sel:self.sel=None;self.drag=False;return
   if self.input.text.startswith(('/','@','＠')) and self.matches():self.input.buffer.reset()
   elif self.detail and self.items:self.detail=None;self.offset=0
   elif self.page:self.close()
   elif self.pending:self.stop()
   else:self.toast('Ctrl+D 退出 · Ctrl+L 清屏')
  @bind('c-c')
  def cancel(e):
   if self.input.text:self.input.buffer.reset()
   elif self.pending:self.stop()
   elif time.monotonic()-self.last_esc<1.5:e.app.exit()
   else:self.last_esc=time.monotonic();self.toast('再按一次 Ctrl+C 退出')
  @bind('c-d')
  def quit(e):
   if not self.input.text:e.app.exit()
   else:self.input.buffer.delete()
  @bind('c-r')
  def resume(e):self.open('resume')
  @bind('c-o')
  def toggle_trace(e):
   if not self.show_trace:self.show_trace=True;self.trace_open=True;self.toast('调用过程已展开')
   else:
    self.trace_open=not self.trace_open
    self.toast('调用过程已展开' if self.trace_open else '调用过程已折叠')
  @bind('f7')
  def switch(e):self.open('main' if self.group else 'group')
  @bind('c-l')
  def clear(e):self.open('clear')
  for key,cmd in zip(['f1','f2','f3','f4','f5','f6'],['help','tickets','inbox','quota','status','history']):
   bind(key)(lambda e,k=cmd:self.open(k))
 def run(self):
  sys.path.insert(0,str(self.c.code))
  import signal
  def bye(*a):
   try:self.room.delete_topic(self.topic.get('id') if isinstance(self.topic,dict) else '')
   except Exception:pass
   os._exit(0)
  for sig in (signal.SIGHUP,signal.SIGTERM):
   try:signal.signal(sig,bye)
   except Exception:pass
  try:
   self.last_poll=-100;self.app.run(pre_run=lambda:self.open('resume') if self.initial_pick else None)
  finally:
   try:self.room.prune_empty()
   except Exception:pass
