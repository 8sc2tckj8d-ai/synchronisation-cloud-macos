#!/usr/bin/env python3
import stat, fcntl, hashlib, json, os, shutil, sys, tempfile, time
from pathlib import Path

os.umask(0o077)
CONFIG = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path.home() / 'Library/Application Support/CloudFolderSync/config.json'
settings = json.loads(CONFIG.read_text())
SRC = Path(settings['source']).expanduser()
DST = Path(settings['destination']).expanduser()
BASE = Path(settings.get('data_directory', str(Path.home() / 'Library/Application Support/CloudFolderSync'))).expanduser()
STATE = BASE / 'state.json'
BACKUP = BASE / 'backups'
LOG = BASE / 'sync.log'
MARKER = settings.get('marker', '.cloud-sync-root')
if not MARKER.startswith('.') or '/' in MARKER or MARKER in ('.','..'):
    raise ValueError('invalid marker')
EXCLUDE = {'.DS_Store', MARKER}
roots = [r.resolve() for r in (SRC, DST, BASE)]
for i, root in enumerate(roots):
    for other in roots[i+1:]:
        if root == other or root in other.parents or other in root.parents:
            raise ValueError('overlapping folders')


def log(s):
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + s
    print(line, flush=True)
    with LOG.open('a') as f: f.write(line + '\n')

def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b''): h.update(block)
    return h.hexdigest()

def scan(root, prior):
    found = {}
    def visit(base):
        for item in os.scandir(base):
            name = item.name
            if name in EXCLUDE or name.startswith(('.~', '.sync-tmp-', '~$')):
                continue
            p = Path(item.path)
            st = p.lstat()
            if stat.S_ISDIR(st.st_mode):
                visit(p)
                continue
            if not stat.S_ISREG(st.st_mode) or name.endswith('.icloud'):
                raise RuntimeError('unsupported file or link: ' + name)
            rel = str(p.relative_to(root))
            old = prior.get(rel, {})
            if old.get('size') == st.st_size and old.get('mtime_ns') == st.st_mtime_ns and old.get('ctime_ns') == st.st_ctime_ns:
                h = old['hash']
            else:
                h = digest(p)
            found[rel] = {'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'ctime_ns': st.st_ctime_ns, 'hash': h}
    visit(root)
    return found

# Un dossier indisponible ne doit jamais être interprété comme une
# demande de suppression de toutes les copies sur l’autre volume.
def check_roots():
    for root in (SRC, DST):
        if root.is_symlink() or not stat.S_ISREG((root / MARKER).lstat().st_mode):
            raise RuntimeError('root or marker unavailable')

def unchanged(p, expected):
    try:
        info = p.lstat()
    except FileNotFoundError:
        if expected is None:
            return
        raise
    if expected is None or not stat.S_ISREG(info.st_mode) or digest(p) != expected:
        raise RuntimeError('file changed during sync: ' + str(p))

def backup(p, side, rel, expected):
    check_roots()
    unchanged(p, expected)
    target = BACKUP / time.strftime('%Y%m%d-%H%M%S') / side / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    n = 1
    while target.exists():
        target = target.with_name(target.name + f'.{n}')
        n += 1
    shutil.copy2(p, target)
    if digest(target) != expected: raise RuntimeError(f'backup mismatch: {rel}')
    unchanged(p, expected)
    return target

def copy(src, dst, expected, before=None):
    check_roots()
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmpname = tempfile.mkstemp(prefix='.sync-tmp-', dir=dst.parent)
    os.close(fd)
    tmp = Path(tmpname)
    try:
        shutil.copy2(src, tmp)
        if digest(tmp) != expected: raise RuntimeError(f'copy mismatch: {src}')
        check_roots()
        unchanged(dst, before)
        # Remplacer la destination seulement après les contrôles de copie.
        os.replace(tmp, dst)
    finally: tmp.unlink(missing_ok=True)

def save(state):
    fd, name = tempfile.mkstemp(prefix='state-', dir=BASE)
    with os.fdopen(fd, 'w') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.flush(); os.fsync(f.fileno())
    os.replace(name, STATE)

def main():
    BASE.mkdir(parents=True, exist_ok=True)
    check_roots()
    prior = json.loads(STATE.read_text()) if STATE.exists() else {'src': {}, 'dst': {}}
    a, b = scan(SRC, prior['src']), scan(DST, prior['dst'])
    if '--check' in sys.argv[2:]:
        log(f'Contrôle en lecture seule : {len(a)} fichiers iCloud, {len(b)} fichiers Google')
        return 0
    if len(prior['src']) >= 2 and (not a or not b):
        raise RuntimeError('empty inventory after populated sync, review required')
    conflicts = []
    for rel in sorted(set(a) | set(b) | set(prior['src']) | set(prior['dst'])):
        x, y = a.get(rel), b.get(rel)
        px, py = prior['src'].get(rel), prior['dst'].get(rel)
        old = (px or py or {}).get('hash')
        if x and y and x['hash'] == y['hash']: continue
        xc = bool(x and x['hash'] != old) if old else bool(x)
        yc = bool(y and y['hash'] != old) if old else bool(y)
        if x and y:
            if xc and yc:
                conflicts.append(rel); log('CONFLIT ' + rel); continue
            if xc:
                backup(DST/rel, 'google', rel, old); copy(SRC/rel, DST/rel, x['hash'], old); log('iCloud → Google ' + rel)
            elif yc:
                backup(SRC/rel, 'icloud', rel, old); copy(DST/rel, SRC/rel, y['hash'], old); log('Google → iCloud ' + rel)
            else:
                conflicts.append(rel); log('CONFLIT état incohérent ' + rel)
        elif x:
            if old and not xc:
                backup(SRC/rel, 'icloud', rel, old)
                check_roots()
                unchanged(DST/rel, None)
                (SRC/rel).unlink()
                log('Suppression Google → iCloud ' + rel)
            elif old and xc:
                conflicts.append(rel); log('CONFLIT suppression Google / modification iCloud ' + rel)
            else:
                copy(SRC/rel, DST/rel, x['hash']); log('iCloud → Google ' + rel)
        elif y:
            if old and not yc:
                backup(DST/rel, 'google', rel, old)
                check_roots()
                unchanged(SRC/rel, None)
                (DST/rel).unlink()
                log('Suppression iCloud → Google ' + rel)
            elif old and yc:
                conflicts.append(rel); log('CONFLIT suppression iCloud / modification Google ' + rel)
            else:
                copy(DST/rel, SRC/rel, y['hash']); log('Google → iCloud ' + rel)
    a, b = scan(SRC, a), scan(DST, b)
    check_roots()
    pa, pb = {}, {}
    for rel in set(a) | set(b) | set(prior['src']) | set(prior['dst']):
        if rel in a and rel in b and a[rel]['hash'] == b[rel]['hash']:
            pa[rel], pb[rel] = a[rel], b[rel]
        elif rel in a or rel in b:
            if rel not in conflicts:
                raise RuntimeError('inventory changed, retry required')
            # Garder la dernière version commune pour que le prochain passage
            # ne considère pas un conflit non résolu comme déjà traité.
            if rel in prior['src'] and rel in prior['dst']:
                pa[rel], pb[rel] = prior['src'][rel], prior['dst'][rel]
    save({'src': pa, 'dst': pb})
    log(f'Fin : {len(a)} fichiers iCloud, {len(b)} fichiers Google, {len(conflicts)} conflit(s)')
    return bool(conflicts)

if __name__ == '__main__':
    try:
        BASE.mkdir(parents=True, exist_ok=True)
        with (BASE/'lock').open('w') as lock:
            try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError: sys.exit(0)
            sys.exit(main())
    except Exception as e:
        BASE.mkdir(parents=True, exist_ok=True)
        log('ERREUR ' + repr(e)); sys.exit(2)
