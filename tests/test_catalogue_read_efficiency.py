"""The catalogue read optimization must not broaden access or leak between requests."""
from sqlalchemy import event
from fastapi.testclient import TestClient
from velora import db, registry
from velora.api import create_app
from velora.db.system import doc_share, role_permission
from velora.permissions import Session, session_as, memoized, has_permission, shared_doctypes


def test_memoized_grants_deny_wins_and_share_scope(site):
    with db.transaction() as conn:
        conn.execute(role_permission.insert(), [
            {'role':'Reader A','doctype':'Customer','permission':'read','allowed':True},
            {'role':'Reader B','doctype':'Customer','permission':'read','allowed':False},
            {'role':'Reader A','doctype':'Customer','permission':'create','allowed':True},
        ])
        conn.execute(doc_share.insert(), [
            {'doctype':'Customer','docname':'EXAMPLE','user_email':'shared@example.test','read':False,'write':True},
            {'doctype':'Customer Group','docname':'OTHER','user_email':'other@example.test','read':True,'write':False},
        ])
    with session_as(Session('reader@example.test',frozenset({'Reader A','Reader B'}))), memoized():
        assert not has_permission(registry.get('Customer'),'read')
        assert has_permission(registry.get('Customer'),'create')
        assert shared_doctypes()==set()
    with session_as(Session('shared@example.test',frozenset({'Reader A'}))), memoized():
        assert has_permission(registry.get('Customer'),'read')
        assert shared_doctypes()=={'Customer'}
    with session_as(Session('other@example.test',frozenset())), memoized():
        assert shared_doctypes()=={'Customer Group'}


def test_catalogue_grants_and_shares_are_not_queried_per_doctype(site):
    seen=[]
    engine=db.get_engine()
    def capture(conn,cursor,statement,parameters,context,executemany):
        seen.append(statement.lower())
    event.listen(engine,'before_cursor_execute',capture)
    try:
        c=TestClient(create_app(auto_init=False))
        r=c.get('/api/doctypes',headers={'X-Velora-User':'reader@example.test','X-Velora-Roles':'Sales User'})
        assert r.status_code==200,r.text
    finally:
        event.remove(engine,'before_cursor_execute',capture)
    assert len([q for q in seen if 'from velora_role_permission ' in q or 'from velora_role_permission\n' in q])<=1
    assert len([q for q in seen if 'from velora_doc_share' in q])<=1
