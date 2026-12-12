#!/usr/bin/env python3
"""Inventory locked, nonoptional npm archives missing from an offline cache.
Presence in npm's request index is not a substitute for npm ci integrity checks.
"""
import argparse, json, subprocess
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cache');p.add_argument('--json',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parents[1]/'frontend'
args=['npm','cache','ls']+(['--cache',a.cache] if a.cache else [])
cache=set(subprocess.check_output(args,cwd=root,text=True).splitlines())
packages=json.loads((root/'package-lock.json').read_text())['packages']
required={v['resolved'] for v in packages.values() if v.get('resolved') and not v.get('optional')}
missing=sorted(u for u in required if 'make-fetch-happen:request-cache:'+u not in cache)
result={'required_unique_nonoptional_archives':len(required),'missing_request_index_entries':len(missing),'missing':missing,'note':'Index audit only; npm ci verifies actual integrity and platform-specific dependencies.'}
print(json.dumps(result,indent=2) if a.json else f'{len(missing)}/{len(required)} required unique archives absent from cache index.\n'+'\n'.join(missing))
raise SystemExit(bool(missing))
