"""Presentation only: no filters, report data or permission decisions are persisted."""
from sqlalchemy import select
from fastapi import Body, Request
from .. import db
from ..db.system import report_layout
from ..exceptions import ValidationError, PermissionDenied
from ..permissions import get_session


def _key(key):
    user = get_session().user
    if not user or user.lower() in {'guest', 'anonymous'}:
        raise PermissionDenied('Sign in to manage report preferences')
    if not isinstance(key, str) or not key.strip() or len(key)>254:
        raise ValidationError('Invalid report preference key')
    if key.startswith(SHARED_PREFIX):
        raise PermissionDenied("Use the company dashboard endpoint")
    return user, key


def normalize(layout):
    if not isinstance(layout, dict): raise ValidationError('Layout must be an object')
    out = {}
    def field(k): return isinstance(k,str) and 0<len(k)<=140
    order=layout.get('order',[])
    if not isinstance(order,list) or len(order)>512 or not all(field(k) for k in order):
        raise ValidationError('Invalid column order')
    out['order']=list(dict.fromkeys(order))
    for key in ('widths','visibility'):
        values=layout.get(key,{})
        if not isinstance(values,dict) or len(values)>512 or not all(field(k) for k in values):
            raise ValidationError('Invalid column preferences')
        for v in values.values():
            if key=='widths' and (type(v) not in (int,float) or not 64<=v<=640): raise ValidationError('Invalid column width')
            if key=='visibility' and type(v) is not bool: raise ValidationError('Invalid visibility')
        out[key]=values
    for key in ('hideBlank','freezeFirst'):
        value=layout.get(key,True)
        if type(value) is not bool: raise ValidationError('Invalid layout option')
        out[key]=value
    count=layout.get('freezeCount',1 if out['freezeFirst'] else 0)
    if type(count) is not int or not 0<=count<=8: raise ValidationError('Freeze up to eight leading columns')
    out['freezeCount']=count
    out['freezeFirst']=count>0
    return out


def get_layout(key):
    owner,key=_key(key)
    with db.transaction() as c:
        return c.execute(select(report_layout.c.layout).where(report_layout.c.owner==owner,report_layout.c.report_key==key)).scalar_one_or_none()


VISUAL_PREFIX = 'visualisation-layout:v1:'
SHARED_PREFIX = 'visualisation-company:v1:'
SHARED_OWNER = '@company-dashboard'


def visual_key(module):
    if not isinstance(module, str) or not module.strip() or len(module) > 200:
        raise ValidationError('Invalid visualisation module')
    return VISUAL_PREFIX + module


def normalize_visual(layout):
    if not isinstance(layout, dict):
        raise ValidationError('Dashboard layout must be an object')
    order = layout.get('order', [])
    if not isinstance(order, list) or len(order) > 4 or not all(isinstance(n, str) and 0 < len(n) <= 140 for n in order):
        raise ValidationError('Select up to four analytical reports')
    order = list(dict.fromkeys(order))
    widths = layout.get('widths', {})
    if not isinstance(widths, dict) or len(widths) > 4 or any(k not in order or type(v) is not int or v not in (1, 2) for k, v in widths.items()):
        raise ValidationError('Invalid dashboard widget width')
    heights = layout.get('heights', {})
    if not isinstance(heights, dict) or len(heights) > 4 or any(k not in order or type(v) is not int or v not in (320, 480, 640) for k, v in heights.items()):
        raise ValidationError('Invalid dashboard widget height')
    return {'order': order, 'widths': widths, **({'heights': heights} if heights else {})}


def save_layout(key, layout):
    owner,key=_key(key)
    data=normalize_visual(layout) if key.startswith(VISUAL_PREFIX) else normalize(layout)
    return _store(owner, key, data)


def _store(owner, key, data):
    with db.transaction() as c:
        dialect=c.dialect.name
        if dialect=='postgresql':
            from sqlalchemy.dialects.postgresql import insert
        elif dialect=='sqlite':
            from sqlalchemy.dialects.sqlite import insert
        else:
            raise ValidationError('Report preferences require SQLite or PostgreSQL')
        stmt=insert(report_layout).values(owner=owner,report_key=key,layout=data)
        c.execute(stmt.on_conflict_do_update(index_elements=['owner','report_key'],set_={'layout':data}))
    return data


def _shared_key(module):
    # Validate authenticated identity and module independently of private keys.
    visual_key(module)
    _key(VISUAL_PREFIX + module)
    return SHARED_PREFIX + module


def _publisher():
    s = get_session()
    return s.user == 'Administrator' or 'System Manager' in s.roles


def _accessible_reports():
    from ..meta.registry import registry
    from .runner import can_run
    return {r.name for r in registry.reports() if r.ref_doctype and can_run(r)}


def company_layout(module):
    key = _shared_key(module)
    with db.transaction() as c:
        stored = c.execute(select(report_layout.c.layout).where(report_layout.c.owner == SHARED_OWNER, report_layout.c.report_key == key)).scalar_one_or_none()
    if stored is None:
        return {'layout': None, 'can_publish': _publisher()}
    layout = normalize_visual(stored)
    allowed = _accessible_reports()
    order = [n for n in layout['order'] if n in allowed]
    filtered = {'order': order, 'widths': {n: v for n, v in layout['widths'].items() if n in order}}
    if layout.get('heights'):
        filtered['heights'] = {n: v for n, v in layout['heights'].items() if n in order}
    return {'layout': filtered, 'can_publish': _publisher()}


def publish_company_layout(module, layout):
    key = _shared_key(module)
    if not _publisher():
        raise PermissionDenied('Only a System Manager can publish a company dashboard')
    clean = normalize_visual(layout)
    if not set(clean['order']) <= _accessible_reports():
        raise PermissionDenied('Publish only accessible registered reports')
    _store(SHARED_OWNER, key, clean)
    return company_layout(module)


def install_routes(app, run):
    @app.get('/api/report-layout')
    def read(request:Request, key:str):
        return run(request,lambda:get_layout(key))
    @app.post('/api/report-layout')
    def write(request:Request, body:dict=Body(...)):
        return run(request,lambda:save_layout(body.get('key'),body.get('layout')))

    @app.get('/api/visualisation/company-layout')
    def read_company(request:Request, module:str):
        return run(request,lambda:company_layout(module))
    @app.post('/api/visualisation/company-layout')
    def write_company(request:Request, body:dict=Body(...)):
        return run(request,lambda:publish_company_layout(body.get('module'),body.get('layout')))
