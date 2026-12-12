"""Check candidate metadata against an extracted Velora source tree before release."""
import json
import re
import sys
from pathlib import Path


def names(root):
    for p in root.rglob('*.json'):
        if not {'doctype', 'report'}.intersection(p.parts):
            continue
        try:
            name = json.loads(p.read_text())['name']
            if isinstance(name, str):
                yield name, p
        except (ValueError, KeyError, TypeError):
            continue


def key(name):
    return re.sub(r'[^a-z0-9]', '', name.lower())


def main(baseline):
    app = Path(__file__).resolve().parent
    existing = {}
    for name, path in names(baseline):
        if 'velora_nexsure' not in path.parts:
            existing.setdefault(key(name), []).append((name, path))
    if not existing:
        raise SystemExit('No baseline metadata found; collision check not valid')
    candidate = list(names(app / 'velora_nexsure'))
    if not candidate:
        raise SystemExit('No candidate metadata found')
    seen = set()
    failures = []
    for name, path in candidate:
        k = key(name)
        if k in existing or k in seen or k.startswith(('nexsure', 'insurance')):
            failures.append((name, str(path), [str(p) for _, p in existing.get(k, [])]))
        seen.add(k)
    if failures:
        raise SystemExit(f'Name collisions or forbidden prefix: {failures}')
    print(f'PASS: {len(candidate)} candidate names against {len(existing)} distinct normalized baseline names')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
