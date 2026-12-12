import json, zipfile, pathlib, collections, ast, sys

def build(source, dest):
    dest=pathlib.Path(dest); dest.mkdir(parents=True,exist_ok=True)
    z=zipfile.ZipFile(source); docs={}; paths={}
    for p in z.namelist():
        if '/doctype/' in p and p.endswith('.json'):
            d=json.loads(z.read(p))
            if d.get('doctype')=='DocType':
                assert d['name'] not in docs
                docs[d['name']]=d; paths[d['name']]=p
    references=[]; removed=[]; fields=collections.Counter(); issues=[]
    for name,d in sorted(docs.items()):
        fields.update(f['fieldtype'] for f in d['fields'])
        for f in d['fields']:
            if f['fieldtype'] in ('Link','Table','Table MultiSelect'):
                target=f.get('options'); references.append(dict(doctype=name,field=f['fieldname'],target=target,kind=f['fieldtype'],internal=target in docs))
                if f['fieldtype']=='Table' and (target not in docs or not docs[target].get('istable')): issues.append([name,f['fieldname'],'Invalid child target'])
        names=[f['fieldname'] for f in d['fields']]; assert len(names)==len(set(names)),name
        # Preserve original source metadata separately; this is a candidate, not native runtime metadata.
        candidate=json.loads(json.dumps(d)); candidate.pop('engine',None)
        drop={f['fieldname'] for f in candidate['fields'] if f['fieldname']=='company' and f['fieldtype']=='Link' and f.get('options')=='Company'}
        candidate['fields']=[f for f in candidate['fields'] if f['fieldname'] not in drop]
        if 'field_order' in candidate: candidate['field_order']=[f for f in candidate['field_order'] if f not in drop]
        for f in sorted(drop): removed.append([name,f])
        folder=dest/'metadata_candidates'/pathlib.Path(paths[name]).parent.name; folder.mkdir(parents=True,exist_ok=True)
        (folder/'metadata.json').write_text(json.dumps(candidate,indent=2)+'\n')
    dependencies=[]
    for p in z.namelist():
        if p.endswith(('.py','.js','.html')):
            s=z.read(p).decode('utf-8',errors='replace'); hits=[k for k in ['frappe','erpnext','ignore_permissions','ignore_user_permissions','frappe.db.sql'] if k in s]
            if hits: dependencies.append(dict(path=p,markers=hits))
    hooks=ast.parse(z.read('nexestate/nexestate/hooks.py').decode()); schedules={}
    for node in hooks.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='scheduler_events' for t in node.targets): schedules=ast.literal_eval(node.value)
    result=dict(doctypes=len(docs),parent=sum(not d.get('istable') for d in docs.values()),children=sum(bool(d.get('istable')) for d in docs.values()),field_types=dict(fields),references=references,removed_company_fields=removed,metadata_issues=issues,dependencies=dependencies,schedules=schedules,source_paths=paths)
    (dest/'inventory.json').write_text(json.dumps(result,indent=2)+'\n'); return result
if __name__=='__main__':
    r=build(sys.argv[1],sys.argv[2]); print({k:r[k] for k in ('doctypes','parent','children','removed_company_fields','metadata_issues')})
