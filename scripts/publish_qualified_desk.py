#!/usr/bin/env python3
"""Stage and verify a newly qualified Desk before replacing historical assets.
Called by release_gate.sh after its required tests pass, or by source preparation. Run on a stopped
staging installation or source tree, not a live serving directory.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def hashes(directory):
    return {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob('*')) if p.is_file()}


def publish(dist, desk):
    if not (dist/'index.html').is_file() or not (dist/'manifest.json').is_file():
        raise ValueError('Missing freshly built index or manifest.')
    expected = hashes(dist)
    if not any(p.startswith('assets/') for p in expected):
        raise ValueError('Missing built assets.')
    # Same filesystem for rename. Verify before touching the existing Desk.
    with tempfile.TemporaryDirectory(prefix='.desk-stage-', dir=desk.parent) as directory:
        stage = Path(directory)/'new'; backup = Path(directory)/'previous'
        shutil.copytree(dist, stage)
        if hashes(stage) != expected:
            raise RuntimeError('Staged Desk differs from tested build.')
        if desk.exists(): desk.rename(backup)
        try:
            stage.rename(desk)
            if hashes(desk) != expected: raise RuntimeError('Published Desk differs from tested build.')
        except BaseException:
            if desk.exists(): shutil.rmtree(desk)
            if backup.exists(): backup.rename(desk)
            raise
    return expected


def main():
    files = publish(ROOT/'frontend/dist', ROOT/'velora/desk')
    out = ROOT/'qualification-output'; out.mkdir(exist_ok=True)
    record = {'desk_files_sha256': files, 'lock_sha256': hashlib.sha256((ROOT/'frontend/package-lock.json').read_bytes()).hexdigest(), 'note':'Asset copy verification only; consult release gate output for actual qualification.'}
    tmp = out/'desk-publication.json.tmp'; tmp.write_text(json.dumps(record, indent=2)); os.replace(tmp,out/'desk-publication.json')
    print(f'Published {len(files)} verified Desk files.')


if __name__ == '__main__': main()
