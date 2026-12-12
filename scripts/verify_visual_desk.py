#!/usr/bin/env python3
"""Reject an incomplete or historical Desk; asset verification, not browser certification."""
import argparse
import json
from pathlib import Path


def verify(directory):
    root = Path(directory).resolve()
    if not (root / 'index.html').is_file():
        raise ValueError('Desk index.html missing')
    manifest = json.loads((root / 'manifest.json').read_text())
    entries = [value for value in manifest.values() if value.get('isEntry')]
    if not entries:
        raise ValueError('Desk manifest has no entry')
    files = set()
    for item in manifest.values():
        for name in [item.get('file'), *item.get('css', []), *item.get('assets', [])]:
            if name is None:
                continue
            p = (root / name).resolve()
            if not p.is_relative_to(root) or not p.is_file() or not p.stat().st_size:
                raise ValueError(f'Missing or invalid Desk asset: {name}')
            files.add(p)
        for key in [*item.get('imports', []), *item.get('dynamicImports', [])]:
            if key not in manifest:
                raise ValueError(f'Missing manifest dependency: {key}')
    js = '\n'.join(p.read_text(encoding='utf-8') for p in files if p.suffix == '.js')
    if not all(marker in js for marker in ('#/visualisation/', 'Visualisation', '/api/visualisation/company-layout')):
        raise ValueError('Stale Desk: Visualisation Centre markers missing')
    print(f'Visualisation Desk verified ({len(files)} manifest assets)')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory')
    verify(p.parse_args().directory)
