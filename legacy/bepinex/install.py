"""Independent, offline Megumin EGO installer. Python 3.10+, standard library only."""
from __future__ import annotations
import argparse, copy, hashlib, json, os, re, shutil, subprocess, sys, uuid
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
VERSION = '0.4.1'
STATE_NAME = 'MeguminEGO_Backup/20309'
SOUND = 'LimbusCompany_Data/StreamingAssets/Assets/Sound/FMODBuilds/Desktop'
META = 'Voice_Default_S6_3.bank'
ASSETS = 'Voice_Default_S6_3.assets.bank'

def digest(data): return hashlib.sha256(data).hexdigest()
def filehash(path):
    with Path(path).open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else digest(f.read())
def read_json(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def json_bytes(obj): return (json.dumps(obj, ensure_ascii=False, indent=2)+'\n').encode('utf8')
def safe_path(base, relative):
    rel = Path(relative)
    if rel.is_absolute() or '..' in rel.parts: raise ValueError('不安全的相对路径')
    target = (base / rel).resolve()
    if not target.is_relative_to(base.resolve()): raise ValueError('路径超出选择的目录')
    return target
def atomic_write(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name+'.megumin-'+uuid.uuid4().hex)
    try:
        with temporary.open('xb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists(): temporary.unlink()

def process_guard():
    if os.name != 'nt': raise RuntimeError('安装仅支持 Windows；请勿在其他系统修改游戏目录。')
    command = "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); Get-CimInstance Win32_Process | Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress"
    run = subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command], capture_output=True, encoding='utf8', errors='strict', check=True, timeout=30, creationflags=0x08000000)
    rows = json.loads(run.stdout.lstrip('\ufeff')); rows = rows if isinstance(rows,list) else [rows]
    active = []
    for row in rows:
        if row['ProcessId'] == os.getpid(): continue
        name = (row.get('Name') or '').lower(); line = (row.get('CommandLine') or '').lower()
        if name == 'limbuscompany.exe' or 'limbusskinmanager' in name or (name.startswith('python') and ('limbus_skin_manager' in line or 'limbusskinmanager' in line)):
            active.append(name)
    if active: raise RuntimeError('请正常关闭游戏和皮肤管理器后重试：'+', '.join(sorted(set(active))))

def patch_locale(raw, kind, translations):
    original = json.loads(raw.decode('utf-8-sig')); updated = copy.deepcopy(original)
    rows = updated.get('dataList')
    if not isinstance(rows,list): raise ValueError('汉化文件 dataList 结构不匹配')
    if kind == 'skill':
        targets = [r for r in rows if r.get('id') == 2030911]
        if len(targets) != 1: raise ValueError('未找到唯一普通觉醒技能 2030911')
        levels = targets[0].get('levelList')
        if not isinstance(levels,list) or not levels or any(not isinstance(t,dict) or 'name' not in t for t in levels): raise ValueError('技能等级结构不匹配')
        for tier in levels: tier['name'] = translations['skill_name']; tier['abName'] = translations['character_name']
    else:
        for event, text in translations['subtitles'].items():
            targets = [r for r in rows if r.get('id') == event]
            if len(targets) != 1 or 'dlg' not in targets[0]: raise ValueError('缺失或重复语音字幕：'+event)
            targets[0]['dlg'] = text
    return raw if original == updated else json_bytes(updated)

def validate_roots(game, cache):
    game = game.resolve(strict=True); cache = cache.resolve(strict=True)
    if not (game/'LimbusCompany.exe').is_file(): raise ValueError('游戏目录应包含 LimbusCompany.exe')
    if not (game/'LimbusCompany_Data').is_dir(): raise ValueError('游戏数据目录不存在')
    if game == cache or game.is_relative_to(cache) or cache.is_relative_to(game): raise ValueError('请选择分别独立的游戏目录和 Unity 缓存目录')
    return game, cache

def checked_payload(relative, expected):
    data = safe_path(ROOT, relative).read_bytes()
    if digest(data) != expected: raise ValueError('分享包文件校验失败：'+relative)
    return data

def make_plan(game, cache):
    from portable_delta import apply_delta
    from standalone_audio import patch_bank_pair
    manifest = read_json(ROOT/'manifest.json'); translations = read_json(ROOT/'translations.json')
    if manifest['version'] != VERSION: raise ValueError('安装器与资源版本不匹配')
    appmanifest = game.parent.parent/'appmanifest_1973530.acf'
    if not appmanifest.is_file(): raise ValueError('缺少 Steam appmanifest_1973530.acf，无法核对游戏版本')
    text = appmanifest.read_text(encoding='utf-8-sig')
    match = re.search(r'"buildid"\s+"(\d+)"',text)
    if not match or match.group(1) != str(manifest['steam_build']): raise ValueError('Steam 游戏版本不在本包支持范围内，不能将补丁套入更新后的游戏')
    # Validate every package asset before touching recipient files.
    for rel, checksum in manifest['checksums'].items(): checked_payload(rel, checksum)
    plan = []; warnings = []
    def add(root, rel, kind, before, after):
        plan.append({'root':root,'relative':rel,'kind':kind,'before_sha256':digest(before),'after_sha256':digest(after),'before':before,'after':after})
    for entry in manifest['visual_files']:
        rel = entry['relative_cache_path']; target = safe_path(cache, rel)
        if not target.is_file(): raise ValueError('缺少 E.G.O 缓存：'+rel+'。请先在游戏中查看/使用该 E.G.O，再关闭游戏。')
        before = target.read_bytes()
        if digest(before) != entry['source_sha256']:
            raise ValueError('E.G.O 缓存不是支持的干净版本。请先还原其他 E.G.O 补丁；游戏更新后不能强行套用：'+rel)
        after = apply_delta(before, checked_payload(entry['payload'],entry['payload_sha256']))
        if digest(after) != entry['target_sha256']: raise ValueError('差分还原结果校验失败')
        add('cache',rel,entry['kind'],before,after)
    meta = safe_path(game,SOUND+'/'+META).read_bytes(); assets = safe_path(game,SOUND+'/'+ASSETS).read_bytes()
    new_assets, new_meta, audio_report = patch_bank_pair(assets,meta,ROOT/'payload/audio')
    add('game',SOUND+'/'+META,'voice_metadata',meta,new_meta)
    add('game',SOUND+'/'+ASSETS,'voice_assets',assets,new_assets)
    locale = 'LimbusCompany_Data/Lang/LLC_zh-CN/'
    for rel,kind in [('Skills_Ego_Personality-03.json','skill'),('EGOVoiceDig/Voice_EGO_DonQuixote_3.json','subtitles')]:
        path = safe_path(game,locale+rel)
        if not path.exists():
            warnings.append('未安装对应中文汉化文件，跳过中文文本：'+rel); continue
        raw = path.read_bytes(); add('game',locale+rel,'locale',raw,patch_locale(raw,kind,translations))
    return plan, warnings, audio_report

def target_for(row, game, cache):
    if row['root'] not in ('game','cache'): raise ValueError('备份记录中的根目录非法')
    return safe_path(game if row['root']=='game' else cache, row['relative'])

def validate_state(state, game, cache, storage):
    if state.get('game') != str(game) or state.get('cache') != str(cache): raise ValueError('备份对应的目录与当前选择不一致，禁止覆盖')
    seen = set()
    for row in state['files']:
        target = target_for(row, game, cache)
        if target in seen: raise ValueError('备份中存在重复目标')
        seen.add(target)
        current=filehash(target); backup=safe_path(storage,row['backup'])
        if backup.exists():
            if filehash(backup) != row['before_sha256']: raise ValueError('备份损坏，停止操作')
        elif state['status']!='preparing' or current!=row['before_sha256']:
            raise ValueError('备份缺失，停止操作')
        if current not in {row['before_sha256'],row['after_sha256']}: raise ValueError('游戏更新或其他 Mod 已修改目标文件，停止覆盖：'+str(target))

def install_plan(plan, game, cache, storage, guard=process_guard):
    guard(); journal = storage/'state.json'
    if journal.exists(): raise ValueError('已有安装记录；请先检查或还原，不能覆盖备份')
    state = {'schema':1,'version':VERSION,'game':str(game),'cache':str(cache),'status':'preparing','utc':datetime.now(timezone.utc).isoformat(),'files':[]}
    # All outputs exist in memory and all baselines are checked before backups/writes.
    for row in plan:
        if filehash(target_for(row,game,cache)) != row['before_sha256']: raise ValueError('目标在规划后已改变')
    for index,row in enumerate(plan):
        backup = 'original/'+str(index)+'.bin'; path = safe_path(storage,backup)
        if path.exists(): raise ValueError('发现未登记备份，停止以免覆盖：'+str(path))
        state['files'].append({k:v for k,v in row.items() if k not in ('before','after')} | {'backup':backup})
    storage.mkdir(parents=True,exist_ok=True)
    atomic_write(journal,json_bytes(state))
    for row,record in zip(plan,state['files']):
        backup=safe_path(storage,record['backup']);atomic_write(backup,row['before'])
        if filehash(backup)!=row['before_sha256']: raise ValueError('原始备份写入校验失败，未修改游戏')
    state['status']='prepared'; atomic_write(journal,json_bytes(state)); completed=[]
    try:
        guard()
        for row in plan:
            target=target_for(row,game,cache)
            if filehash(target) != row['before_sha256']: raise ValueError('目标在安装期间改变')
            if row['before_sha256'] != row['after_sha256']:
                atomic_write(target,row['after']); completed.append(row)
            if filehash(target) != row['after_sha256']: raise ValueError('写入后校验失败')
        state['status']='installed'; atomic_write(journal,json_bytes(state))
    except Exception:
        errors=[]
        for row in reversed(completed):
            target=target_for(row,game,cache)
            try:
                if filehash(target)!=row['after_sha256']: raise ValueError('回退前目标被外部修改')
                atomic_write(target,row['before'])
            except Exception as exc: errors.append(str(exc))
        state['status']='rollback_failed' if errors else 'rolled_back'; state['rollback_errors']=errors
        atomic_write(journal,json_bytes(state)); raise
    return state

def restore_state(state, game, cache, storage, guard=process_guard):
    guard(); validate_state(state,game,cache,storage)
    if state['status']=='preparing':
        for row in state['files']:
            backup=safe_path(storage,row['backup'])
            if not backup.exists():
                data=target_for(row,game,cache).read_bytes()
                if digest(data)!=row['before_sha256']: raise ValueError('备份准备中断后原文件已变化')
                atomic_write(backup,data)
    # Keep backups and journal after restore. Interrupted restore is resumable.
    state['status']='restoring'; atomic_write(storage/'state.json',json_bytes(state))
    for row in state['files']:
        target=target_for(row,game,cache); current=filehash(target)
        if current==row['before_sha256']: continue
        if current!=row['after_sha256']: raise ValueError('还原期间文件变化，停止')
        atomic_write(target,safe_path(storage,row['backup']).read_bytes())
        if filehash(target)!=row['before_sha256']: raise ValueError('还原校验失败')
    state['status']='restored'; atomic_write(storage/'state.json',json_bytes(state))
    return state

def choose_dir(label, suggestion=None):
    print(label)
    if suggestion: print('检测到：'+str(suggestion))
    value=input('输入目录路径'+('（回车采用检测结果）' if suggestion else '')+'：').strip().strip('"')
    return Path(value) if value else suggestion

def detect_game():
    candidates=[]
    if os.name=='nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam') as key: steam=Path(winreg.QueryValueEx(key,'SteamPath')[0])
            candidates.append(steam/'steamapps/common/Limbus Company')
            vdf=steam/'steamapps/libraryfolders.vdf'
            if vdf.exists():
                candidates += [Path(p.replace('\\\\','\\'))/'steamapps/common/Limbus Company' for p in re.findall(r'"path"\s+"([^"]+)"',vdf.read_text(encoding='utf8'))]
        except (OSError,ValueError): pass
    return next((p for p in candidates if (p/'LimbusCompany.exe').is_file()),None)

def detect_cache():
    candidates=[Path.home()/'AppData/LocalLow/Unity/ProjectMoon_LimbusCompany']
    candidates += [Path(chr(c)+':/UNity/ProjectMoon_LimbusCompany') for c in range(67,91)]
    manifest=read_json(ROOT/'manifest.json'); relative=manifest['visual_files'][0]['relative_cache_path']
    return next((p for p in candidates if (p/relative).is_file()),None)

def main():
    parser=argparse.ArgumentParser(description='惠惠 E.G.O 独立安装与还原，不需要皮肤管理器。')
    parser.add_argument('action',choices=['inspect','install','restore'],nargs='?')
    parser.add_argument('--game',type=Path); parser.add_argument('--cache',type=Path)
    args=parser.parse_args()
    if args.action is None:
        print('惠惠·爆裂魔法 v'+VERSION+'\n1 检查\n2 安装\n3 还原')
        args.action={'1':'inspect','2':'install','3':'restore'}.get(input('请选择：').strip())
        if not args.action: raise ValueError('未选择有效操作')
    game=args.game or choose_dir('选择包含 LimbusCompany.exe 的游戏文件夹。',detect_game())
    cache=args.cache or choose_dir('选择 ProjectMoon_LimbusCompany 缓存文件夹。',detect_cache())
    if not game or not cache: raise ValueError('需要游戏和缓存目录')
    game,cache=validate_roots(game,cache); storage=safe_path(game,STATE_NAME); journal=storage/'state.json'
    if journal.exists():
        state=read_json(journal); validate_state(state,game,cache,storage)
        if args.action=='restore': restore_state(state,game,cache,storage); print('已还原为本工具安装前的文件，备份继续保留。'); return
        if args.action=='inspect': print('安装记录状态：'+state['status']+'；备份和当前文件校验通过。'); return
        if state['status']=='installed':
            if state.get('version')!=VERSION: raise ValueError('已安装其他版本；请先选择还原，再安装当前版本')
            if all(filehash(target_for(r,game,cache))==r['after_sha256'] for r in state['files']):
                print('已经安装，无需重复操作。'); return
            raise ValueError('安装记录与当前文件混合，请先还原')
        if state['status'] in ('restored','rolled_back'):
            # Archive verified old journal/backups, preserving recoverability.
            archived=storage.with_name(storage.name+'-history-'+uuid.uuid4().hex)
            if archived.resolve().parent!=storage.resolve().parent or not archived.resolve().is_relative_to(game): raise ValueError('归档目标超出游戏目录')
            if args.action=='install':
                process_guard(); plan,warnings,audio=make_plan(game,cache)
                storage.rename(archived)
                install_plan(plan,game,cache,storage)
                print('\n'.join(warnings)); print('已重新安装，旧备份保存在：'+str(archived)); return
        raise ValueError('有未完成事务，请执行还原后再安装')
    if args.action=='restore': raise ValueError('未发现本工具创建的备份，不能猜测或覆盖原版')
    plan,warnings,audio=make_plan(game,cache)
    for row in plan: print(row['kind']+': '+row['relative'])
    for warning in warnings: print('提示：'+warning)
    if args.action=='install':
        install_plan(plan,game,cache,storage)
        print('安装完成。重启游戏后使用普通觉醒「以爱与憎之名」。备份：'+str(storage))
    else: print('检查通过，未修改游戏文件。')

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as error:
        print('停止：'+str(error),file=sys.stderr); sys.exit(1)
