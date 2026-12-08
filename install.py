"""Portable local installer. No downloads, compiler, administrator rights or manager."""
from pathlib import Path
import os,sys,json,hashlib,subprocess,shutil,uuid
ROOT=Path(__file__).resolve().parent
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def safe(root,rel):
 p=(root/rel).resolve();assert p.is_relative_to(root.resolve()),'安装包包含不安全的相对路径，已停止操作';return p
def atomic(p,data):
 tmp=p.with_name(p.name+'.mod-'+uuid.uuid4().hex);tmp.write_bytes(data);os.replace(tmp,p)
def guard():
 p=subprocess.run(['tasklist','/FI','IMAGENAME eq LimbusCompany.exe','/FO','CSV','/NH'],capture_output=True)
 if p.returncode or b'limbuscompany.exe' in p.stdout.lower():raise RuntimeError('请先正常退出边狱公司，再重新运行。')
def commit(root,changes):
 state=root/'Backup';state.mkdir(exist_ok=True);journal=state/'state.json'
 if journal.exists():raise RuntimeError('本包已有安装记录，请先使用本包卸载程序还原；不要删除 Backup 备份文件夹。')
 entries=[]
 for i,(p,before,after) in enumerate(changes):
  assert p.read_bytes()==before,'准备期间目标文件被其他程序修改，已停止操作'
  backup=state/(str(i)+'.bin');backup.write_bytes(before)
  entries.append({'path':str(p),'backup':backup.name,'before':sha(before),'after':sha(after)})
 record={'status':'prepared','files':entries};atomic(journal,json.dumps(record,indent=2).encode())
 try:
  for p,before,after in changes:
   assert p.read_bytes()==before;atomic(p,after);assert sha(p.read_bytes())==sha(after)
  record['status']='installed';atomic(journal,json.dumps(record,indent=2).encode())
 except BaseException:
  for p,before,after in changes:atomic(p,before)
  record['status']='rolled_back';atomic(journal,json.dumps(record,indent=2).encode());raise
def restore(root):
 folder=root/'Backup';journal=folder/'state.json';d=read(journal)
 if d['status']!='installed':raise RuntimeError('没有可还原的成功安装记录。')
 for r in d['files']:
  if sha(Path(r['path']).read_bytes())!=r['after']:raise RuntimeError('安装后文件又被修改，请先卸载后来安装的模组。本次不会覆盖：'+r['path'])
  assert sha((folder/r['backup']).read_bytes())==r['before']
 for r in d['files']:atomic(Path(r['path']),(folder/r['backup']).read_bytes())
 d['status']='restored';atomic(journal,json.dumps(d,indent=2).encode())
 archived=root/('Backup-restored-'+uuid.uuid4().hex[:8]);os.replace(folder,archived)
def prepare(root,cache,game=None):
 m=read(root/'manifest.json');changes=[]
 for row in m['files']:
  p=safe(cache,row['relative']);before=p.read_bytes();after=safe(root,row['payload']).read_bytes()
  assert sha(after)==row['sha256'],'安装包资源校验失败，请重新完整解压'
  if sha(before) not in row['allowed_before']:raise RuntimeError('资源版本不匹配或已安装其他模组，请先还原对应模组，不要强制覆盖：'+str(p))
  changes.append((p,before,after))
 if game:
  import audio_patch
  b=game/'LimbusCompany_Data/StreamingAssets/Assets/Sound/FMODBuilds/Desktop';pa=b/'Voice_Default_S6_3.assets.bank';pm=b/'Voice_Default_S6_3.bank';aa=pa.read_bytes();mm=pm.read_bytes()
  na,nm,_=audio_patch.patch_bank_pair(aa,mm,root/'Assets/Audio');changes.extend([(pa,aa,na),(pm,mm,nm)])
 return changes
def main():
 guard()
 if len(sys.argv)>1 and sys.argv[1]=='restore':
  if not (ROOT/'Backup/state.json').exists(): raise RuntimeError('没有找到本包的安装备份，请从当初安装时的文件夹运行卸载程序。')
  restore(ROOT);print('还原成功。');return
 default=Path(os.environ['USERPROFILE'])/'AppData/LocalLow/Unity/ProjectMoon_LimbusCompany'
 print('菲比 v0.4.2 ｜ 作者 wind\n同一皮肤请只用一种安装方式。从管理器切换过来前，请先在原管理器中还原。')
 cache=Path(input('游戏缓存文件夹（直接回车使用 '+str(default)+'）：').strip().strip('"') or default)
 game=None
 if input('同时安装菲比语音吗？输入 Y 确认，直接回车跳过：').strip().lower() in ('y','yes','是'):game=Path(input('请输入 Steam 中边狱公司的游戏文件夹（含 LimbusCompany.exe）：').strip().strip('"'))
 changes=prepare(ROOT,cache,game)
 print('已校验',len(changes),'个文件；原文件将保存在本包的 Backup 文件夹。')
 if input('开始安装吗？输入 Y 确认，直接回车取消：').strip().lower() not in ('y','yes','是'):return
 guard();commit(ROOT,changes);print('安装成功。请保留本文件夹和 Backup，卸载时需要它们。')
if __name__=='__main__':
 try:main()
 except Exception as e:
  import traceback
  try: (ROOT/'安装错误日志.txt').write_text(traceback.format_exc(),encoding='utf-8-sig')
  except OSError: pass
  print('操作未完成。')
  if isinstance(e,FileNotFoundError): print('缺少所需文件或路径不正确：',e.filename,'\n请完整解压安装包，并检查缓存或游戏目录。')
  elif isinstance(e,PermissionError): print('无法写入文件，请关闭游戏和管理器，并检查文件夹是否只读。')
  elif isinstance(e,(RuntimeError,AssertionError)) and str(e): print(str(e))
  else: print('资源或语音校验未通过，或发生了意外错误。请检查安装错误日志.txt；不要强制覆盖。')
  sys.exit(1)
