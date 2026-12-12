"""Audit: every DocType controller loads; every dotted path declared in each app's hooks resolves to a callable."""
import tempfile, importlib, re, sys, json
import velora
apps=["velora_erp","velora_projectone","velora_admin","velora_governance","energyone","carematrix","pmsone"]
d=tempfile.mkdtemp()
velora.configure(db_url="sqlite:///"+d+"/t.db", apps=apps+["velora_notify","velora_search"], developer_mode=True)
velora.init()
from velora.meta.registry import registry
bad=[]
for m in registry.all():
    try: registry.controller_for(m.name)
    except Exception as e: bad.append((m.app,m.name,type(e).__name__,str(e)[:110]))
print("DocTypes:",len(list(registry.all())),"controller failures:",len(bad))
for b in bad: print("  CTRL",b)
PATH=re.compile(r"^[A-Za-z_][\w]*(\.[A-Za-z_]\w*)+$")
def resolve(p):
    try:
        importlib.import_module(p); return None
    except ModuleNotFoundError: pass
    except Exception as e: return f"import error {type(e).__name__}: {e}"
    parts=p.split("."); 
    for i in range(len(parts)-1,0,-1):
        try: mod=importlib.import_module(".".join(parts[:i]))
        except ModuleNotFoundError as e:
            if e.name and ".".join(parts[:i]).startswith(e.name): continue
            return f"missing dependency {e.name}"
        except Exception as e: return f"import error {type(e).__name__}: {e}"
        obj=mod
        try:
            for a in parts[i:]: obj=getattr(obj,a)
        except AttributeError: return "attribute not found"
        return None if (callable(obj) or isinstance(obj,type(sys))) else "not callable"
    return "module not found"
def walk(v,out):
    if isinstance(v,str):
        if PATH.match(v) and v.split(".")[0] in apps+["velora_notify","velora_search","velora"]: out.add(v)
    elif isinstance(v,dict):
        for x in v.values(): walk(x,out)
    elif isinstance(v,(list,tuple)):
        for x in v: walk(x,out)
tot=0; broken=[]; hook_import_failures=[]
for app in apps+["velora_notify","velora_search"]:
    try: h=importlib.import_module(app+".hooks")
    except Exception as e: hook_import_failures.append((app,str(e))); print("HOOKS IMPORT FAIL",app,e); continue
    paths=set()
    for k in dir(h):
        if k.startswith("_") or k in ("app_name","app_title","app_description","required_apps","required_velora","required_packages"): continue
        walk(getattr(h,k),paths)
    for p in sorted(paths):
        tot+=1; r=resolve(p)
        if r: broken.append((app,p,r))
print("hook paths checked:",tot,"unresolved:",len(broken))
for b in broken: print("  HOOK",b)
# script reports must expose execute()
rb=[]
n=0
for r in registry.reports():
    if getattr(r,"type","")!="script": continue
    n+=1
    try:
        mod=importlib.import_module(r.controller_module)
        if not callable(getattr(mod,"execute",None)): rb.append((r.app,r.name,"no execute"))
    except Exception as e: rb.append((r.app,r.name,f"{type(e).__name__}: {str(e)[:80]}"))
print("script reports:",n,"broken:",len(rb)); [print("  REPORT",x) for x in rb]
# whitelisted-function references in client scripts / print formats are out of scope here

velora.shutdown()
if bad or broken or rb or hook_import_failures:
    raise SystemExit(1)
