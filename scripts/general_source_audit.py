#!/usr/bin/env python3
"""Repeatable static source inventory, not a production or accounting certification."""
import ast
import json
import re
from collections import defaultdict, Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def run():
    areas=[ROOT/'velora',ROOT/'velora_notify',ROOT/'velora_search',*sorted((ROOT/'apps').iterdir()),ROOT/'frontend',ROOT/'tests',ROOT/'scripts']
    issues=[]; inventory=[]; docs=defaultdict(list)
    for root in areas:
        if not root.is_dir(): continue
        files=[p for p in root.rglob('*') if p.is_file() and 'legacy_apps' not in p.relative_to(root).parts and not set(p.relative_to(root).parts)&{'__pycache__','.pytest_cache','node_modules','.git','dist','qualification-output'}]
        metadata=[]; reports=[]; py=0; js=0; json_count=0
        for p in files:
            rel=str(p.relative_to(ROOT))
            if p.suffix=='.py':
                py+=1
                try: ast.parse(p.read_text(encoding='utf-8'),filename=rel)
                except (SyntaxError,UnicodeError) as e: issues.append(dict(kind='Python syntax',file=rel,detail=str(e)))
            elif p.suffix=='.json':
                json_count+=1
                try: d=json.loads(p.read_text(encoding='utf-8'))
                except (ValueError,UnicodeError) as e: issues.append(dict(kind='JSON syntax',file=rel,detail=str(e)));continue
                if not isinstance(d,dict): continue
                if 'doctype' in p.parts and p.parent.name==p.stem and 'fields' in d and 'name' in d:
                    metadata.append(d);docs[d['name']].append(rel)
                    fields=Counter(f.get('fieldname') for f in d['fields'] if isinstance(f,dict) and f.get('fieldname'))
                    for field,n in fields.items():
                        if n>1: issues.append(dict(kind='Duplicate field',file=rel,detail=field))
                    if re.sub(r'[^a-z0-9]+','_',d['name'].lower()).strip('_')!=p.stem:
                        issues.append(dict(kind='Name/path mismatch',file=rel,detail=d['name']))
                if 'report' in p.parts and p.parent.name==p.stem:reports.append(rel)
            elif p.suffix in {'.js','.ts','.tsx','.jsx'} and 'desk' not in p.parts: js+=1
        inventory.append(dict(area=str(root.relative_to(ROOT)),python_files=py,source_js_ts_files=js,json_files=json_count,doctype_json=len(metadata),child_doctype_json=sum(bool(d.get('istable')) for d in metadata),report_json=len(reports),test_files=sum(p.name.startswith('test_') and p.suffix=='.py' for p in files)))
    return dict(inventory=inventory,issues=issues,duplicate_doctype_names={k:v for k,v in docs.items() if len(v)>1},limitations=['Static file inventory only; dynamic registrations and code-defined reports are not counted as metadata files.','Duplicate names across optional apps require compatibility review, not automatic deletion.','No live database, browser, authorization completeness, accounting standards or dependency vulnerability certification.'])

if __name__=='__main__':
    result=run()
    print(json.dumps(result,indent=2))
    raise SystemExit(bool(result['issues']))
