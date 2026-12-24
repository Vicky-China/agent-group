import os,sys,shutil,re,json,fcntl,tempfile,urllib.parse
from pathlib import Path
import room
root=room.root
config=root/'ai.json'
def read():
 return json.loads(config.read_text()) if config.exists() else {}
def refresh():
 room.targets[:]=list(getattr(room,'BUILTIN_TARGETS',room.targets[:4]))
 for k in list(room.alias):
  if k not in room.RESERVED and ':' not in k:room.alias.pop(k)
 room.register_providers()
def listing():
 managed=read()
 return [('接入 AI','用下列命令管理本机群成员。添加后输入 @名称 消息。'),
 ('/ai add','名称 WSL命令 [参数…] · 提示词默认走标准输入'),
 ('/ai api','名称 接口根地址 模型 [密钥环境变量名]'),
 ('/ai test','名称 · 发送一次固定测试，可能计费'),
 ('/ai remove','名称 · 仅移除通过此入口添加的成员'),
 ('示例','/ai api local http://127.0.0.1:11434/v1 qwen3:8b')]+[
 ('@'+k,managed.get(k,{}).get('kind','内置 / 插件')+'  '+managed.get(k,{}).get('model','')) for k in sorted(set(room.provider_names())|{'superagent','codex','ollama','qoder'})]
def run(args):
 room.initialize()
 if not args or args[0] in ('list','help','--help'):return listing()
 op=args[0]
 if len(args)<2:raise ValueError('缺少名称。运行 superagent ai list 查看说明。')
 name=args[1].lstrip('@').lower();rest=args[2:]
 if not re.fullmatch(r'[\w.-]{1,48}',name):raise ValueError('名称只允许字母、数字、点、短横线和下划线')
 if op=='test':
  if name not in read():raise ValueError('仅测试新增成员')
  (root/'ai-test').mkdir(exist_ok=True,mode=0o700)
  try:
   result=room.providers().call(name,dict(prompt='Reply only OK',model=None,cwd=str(root/'ai-test'),timeout=45))
   if not result.get('text','').strip():raise ValueError('empty')
  except Exception as e:raise ValueError('测试失败 '+type(e).__name__+'，请核对服务、命令、模型及密钥来源。') from None
  return [('@'+name,'已收到回复')]
 with (root/'ai.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  data=read()
  if op=='remove':
   if name not in data:raise ValueError('未找到此入口添加的成员')
   with room.connect() as c:
    if c.execute("select 1 from msgs where target=? and state in ('pending','running')",(name,)).fetchone():raise ValueError('成员仍在处理消息')
   del data[name]
  else:
   if name in room.RESERVED or name in room.alias or name in {x.lower() for x in room.provider_names()+list(room.member_names())}:raise ValueError('名称已占用')
   if op=='add' and rest:
    if rest[0]=='--':rest=rest[1:]
    if not rest or not shutil.which(rest[0]):raise ValueError('找不到该 WSL 可执行文件，请使用绝对路径')
    if re.search(r'(?i)(?:api[-_]?key|token|password|secret|bearer|sk-)', ' '.join(rest)):raise ValueError('禁止在命令中填写密钥，请用工具自己的登录方式')
    data[name]=dict(kind='CLI',command=[str(Path(shutil.which(rest[0])).resolve()),*rest[1:]])
   elif op=='api' and len(rest) in (2,3):
    url,model=rest[:2];key=rest[2] if len(rest)==3 else ''
    u=urllib.parse.urlsplit(url)
    if not u.hostname or u.username or u.password or u.query or u.fragment or not (u.scheme=='https' or u.scheme=='http' and u.hostname in ('localhost','127.0.0.1','::1')):raise ValueError('请使用 HTTPS 或本机 HTTP 地址，不含认证和查询串')
    if key and not re.fullmatch('[A-Z_][A-Z0-9_]{0,79}',key):raise ValueError('只填写环境变量名，不填写密钥')
    if not re.fullmatch(r'[a-zA-Z0-9_./:-]{1,120}',model):raise ValueError('模型名格式不正确')
    data[name]=dict(kind='API',url=url.rstrip('/'),model=model,key=key)
   else:raise ValueError('参数错误，运行 superagent ai list 查看用法')
  with tempfile.NamedTemporaryFile('w',dir=root,delete=False) as tmp:json.dump(data,tmp,ensure_ascii=False)
  os.replace(tmp.name,config)
 refresh()
 return [('@'+name,'已移除' if op=='remove' else '已添加 · 用 /ai test '+name+' 测试')]
