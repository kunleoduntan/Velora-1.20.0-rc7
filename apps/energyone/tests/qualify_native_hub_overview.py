from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
import velora
from velora.meta.registry import registry
from velora.app_hubs import visible_app_hubs
from velora.permissions import has_permission
from velora.reporting.runner import can_run
from velora.document import get_count, get_group_by, get_aggregate
with TemporaryDirectory() as td:
    cfg=velora.configure(db_url='sqlite:///'+str(Path(td)/'test.db'),apps=['velora_erp','velora_projectone','energyone'],developer_mode=True)
    velora.init(cfg)
    try:
        velora.migrate()
        print("apps",registry.apps,"extensions",[(x.get("name"),len(x.get("app_hubs",[]))) for x in registry.app_extensions()],"doccount",len(registry.all()))
        hubs=visible_app_hubs(registry,lambda d:has_permission(d,'read'),can_run)
        hubs=[h for h in hubs if h['app']=='energyone']
        assert len(hubs)==17,len(hubs)
        from velora.db.tables import get_table
        from velora import db
        from datetime import date
        t = get_table('Well Production Daily Report')
        # Isolated SQL fixtures, deliberately bypass business workflow; no production data.
        with db.transaction() as conn:
            for name, unit, volume, day, status in [('metric-a','bbl',10,date(2026,11,1),1),('metric-b','bbl',20,date(2026,11,30),1),('metric-c','m3',99,date(2026,11,3),1),('metric-d','bbl',100,date(2026,11,3),0),('metric-e','bbl',200,date(2026,11,3),2),('metric-f','bbl',300,date(2026,10,31),1)]:
                conn.execute(t.insert().values(name=name,oil_volume_unit=unit,oil_volume=volume,production_date=day,docstatus=status))
        totals=Counter()
        for w in [w for h in hubs for w in h['overview'] if w['kind']=='metric']:
            filters=list(w['filters'])
            if w['submitted_only']: filters.append(['docstatus','=',1])
            elif w.get('exclude_cancelled'): filters.append(['docstatus','in',[0,1]])
            if w.get('date_field'): filters.append([w['date_field'],'between',['2026-11-01','2026-11-30']])
            if w['operation']=='sum':
                result=get_aggregate(w['target'],[w['field']],filters)[w['field']]
                if w['id']=='metric-oil-bbl': assert result==30,result
                if w['id']=='metric-oil-m3': assert result==99,result
                if w['id']=='metric-gas-sm3': assert result is None,result
            else: assert get_count(w['target'],filters)>=0

        for h in hubs:
            for w in h['overview']:
                if w['kind']=='count': assert get_count(w['target'])>=0
                elif w['kind']=='status': assert isinstance(get_group_by(w['target'],'status'),list)
                totals[w['kind']]+=1
        assert totals=={'count':50,'status':12,'report':16,'metric':37},totals
        print('Native migrated SQLite hub overview:',len(hubs),dict(totals))
    finally: velora.shutdown()
