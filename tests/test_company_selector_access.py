"""Company selector and explicit-request authorisation regression tests."""
from sqlalchemy import update
from test_platform import H, clean_state, hdr, login, plat  # noqa: F401
from velora.db.system import company_user_role


def test_profile_only_lists_usable_memberships_and_hides_stale_default(plat):
    c = plat.client()
    assert login(c, 'bob@example.com').status_code == 200
    assert [x['id'] for x in c.get('/api/auth/me', headers=H).json()['data']['companies']] == [plat.B]
    assert c.post('/api/auth/default-company', headers=H, json={'company_id': plat.B}).status_code == 200
    plat.plane.registry.set_status(plat.B, 'suspended')
    p = c.get('/api/auth/me', headers=H).json()['data']
    assert p['companies'] == [] and p['active_company'] is None and p['default_company'] is None
    assert c.get('/api/doctypes', headers=hdr(plat.B)).status_code == 423


def test_empty_company_roles_fail_closed_and_other_company_not_touched(plat, monkeypatch):
    c = plat.client()
    assert login(c).status_code == 200
    site = plat.plane.router.site_for(plat.plane.registry.get_company(plat.A))
    with site.engine.begin() as conn:
        conn.execute(update(company_user_role).where(company_user_role.c.user_email == 'alice@example.com').values(roles=[]))
    p = c.get('/api/auth/me', headers=H).json()['data']
    assert [x['id'] for x in p['companies']] == [plat.B]
    assert c.get('/api/doctypes', headers=hdr(plat.A)).status_code == 403
    original = plat.plane.identity._company_roles
    seen = []
    def track(company, *args, **kwargs):
        seen.append(company['id'])
        return original(company, *args, **kwargs)
    monkeypatch.setattr(plat.plane.identity, '_company_roles', track)
    assert c.get('/api/doctypes', headers=hdr(plat.B)).status_code == 200
    assert seen == [plat.B]


def test_locked_domain_limits_profile_switch_and_default(plat):
    plat.plane.registry.add_domain('locked.example.com', plat.A, primary=True, locked=True)
    c = plat.client(base_url='http://locked.example.com')
    assert login(c).status_code == 200
    p = c.get('/api/auth/me', headers=H).json()['data']
    assert [x['id'] for x in p['companies']] == [plat.A]
    assert p['active_company'] == plat.A
    for route in ('switch-company', 'default-company'):
        assert c.post('/api/auth/' + route, headers=H, json={'company_id': plat.B}).status_code == 403
    plat.plane.registry.set_tenant_status('Enterprise Group', 'suspended', actor='test')
    assert c.get('/api/auth/me', headers=H).json()['data']['companies'] == []
