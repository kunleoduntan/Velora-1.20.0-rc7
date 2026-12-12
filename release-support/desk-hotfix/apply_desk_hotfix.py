#!/usr/bin/env python3
"""Apply the verified CSS-only overlay to the exact Complete-v5 prebuilt Desk. Dry run unless --apply."""
import argparse, hashlib, json, os, shutil, tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
M=json.loads((HERE/'hotfix-manifest.json').read_text())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def fail(msg):raise SystemExit('REFUSED: '+msg)
def atomic_copy(src,dst,mode_from=None):
    with tempfile.NamedTemporaryFile(dir=dst.parent,prefix='.velora-hotfix-',delete=False) as f:
        tmp=Path(f.name)
        f.write(src.read_bytes());f.flush();os.fsync(f.fileno())
    try:
        shutil.copymode(mode_from or src,tmp)
        if mode_from is not None and hasattr(os,'chown') and os.geteuid()==0:
            st=mode_from.stat();os.chown(tmp,st.st_uid,st.st_gid)
        os.replace(tmp,dst)
    finally:
        tmp.unlink(missing_ok=True)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--desk',required=True,type=Path,help='Active Velora Desk static directory containing index.html and assets/')
    ap.add_argument('--apply',action='store_true',help='Apply after successful exact-hash validation')
    a=ap.parse_args();desk=a.desk.resolve();idx=desk/'index.html';assets=desk/'assets';base=assets/M['base_css'];overlay=assets/M['overlay']
    for p in (idx,base,HERE/'index.html',HERE/M['overlay']):
        if not p.is_file() or p.is_symlink():fail(f'Missing or unexpected symbolic link: {p}')
    if assets.is_symlink() or overlay.is_symlink():fail('Unexpected symbolic link in Desk assets')
    if digest(base)!=M['base_css_sha256']:fail('Installed base stylesheet is not the exact Complete-v5 asset. Do not overwrite another release.')
    if digest(HERE/'index.html')!=M['index_after_sha256'] or digest(HERE/M['overlay'])!=M['overlay_sha256']:fail('Patch payload integrity check failed')
    if digest(idx)==M['index_after_sha256']:
        if overlay.is_file() and digest(overlay)==M['overlay_sha256']:
            print('Already applied and verified.');return
        fail('Index is patched but overlay is missing or invalid; restore the backup before retrying.')
    if digest(idx)!=M['index_before_sha256']:fail('Installed index does not match Complete-v5. No files changed.')
    if overlay.exists() and (not overlay.is_file() or digest(overlay)!=M['overlay_sha256']):fail('Existing overlay file does not match patch')
    print(f'Validated exact Desk baseline: {desk}')
    if not a.apply:
        print('Dry run passed. No files changed. Repeat with --apply after backup and staging review.');return
    backup=desk/'index.html.before-primary-action-fix'
    if backup.exists() and (backup.is_symlink() or not backup.is_file() or digest(backup)!=M['index_before_sha256']):fail('Existing backup does not match baseline')
    if not backup.exists():atomic_copy(idx,backup,idx)
    if not overlay.exists():atomic_copy(HERE/M['overlay'],overlay,base)
    atomic_copy(HERE/'index.html',idx,idx)
    if digest(idx)!=M['index_after_sha256'] or digest(overlay)!=M['overlay_sha256']:fail('Post-application hash check failed')
    print('Applied and verified. Hard-refresh the browser. Rollback: restore index.html.before-primary-action-fix as index.html; the unused overlay may remain.')
    print('This CSS-only runtime hotfix is not a fresh Vite build. Official prebuilt release integrity requires a later clean build.')
if __name__=='__main__':main()
