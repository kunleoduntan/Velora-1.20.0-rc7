from types import SimpleNamespace
import pytest
from sqlalchemy import create_engine
from velora.exceptions import PermissionDenied, ValidationError
from velora.controlplane.role_admin import RoleAdministration

ADMIN = SimpleNamespace(is_company_admin=True, email='admin@company.test', roles={'System Manager'})
USER = SimpleNamespace(is_company_admin=False, email='user@company.test', roles={'Accounts User'})


def service():
    return RoleAdministration(create_engine('sqlite://'))


def test_role_crud_permissions_and_field_restrictions_are_company_local():
    svc = service()
    svc.create_role(ADMIN, 'Accounts Clerk', 'Post invoices and receipts')
    assert svc.set_permission(ADMIN, 'Accounts Clerk', 'Sales Invoice', 'read') == {
        'role': 'Accounts Clerk', 'doctype': 'Sales Invoice', 'permission': 'read', 'allowed': True}
    svc.set_permission(ADMIN, 'Accounts Clerk', 'Sales Invoice', 'submit', False)
    svc.set_field_access(ADMIN, 'Accounts Clerk', 'Customer', 'tax_id', 'hidden')
    result = svc.effective_permissions(ADMIN, 'Accounts Clerk')
    assert {'doctype':'Sales Invoice','permission':'read','allowed':True} in result['permissions']
    assert {'doctype':'Sales Invoice','permission':'submit','allowed':False} in result['permissions']
    assert {'doctype':'Customer','fieldname':'tax_id','access':'hidden'} in result['fields']


def test_role_inheritance_cycle_rejected_and_deny_overrides_allow():
    svc = service()
    svc.create_role(ADMIN, 'Finance Base')
    svc.create_role(ADMIN, 'Finance Manager')
    svc.set_permission(ADMIN, 'Finance Base', 'Payment Entry', 'read', True)
    svc.set_permission(ADMIN, 'Finance Manager', 'Payment Entry', 'read', False)
    svc.set_inheritance(ADMIN, 'Finance Manager', ['Finance Base'])
    effective = svc.effective_permissions(ADMIN, 'Finance Manager')
    assert effective['permissions'] == [{'doctype':'Payment Entry','permission':'read','allowed':False}]
    with pytest.raises(ValidationError):
        svc.set_inheritance(ADMIN, 'Finance Base', ['Finance Manager'])


def test_admin_boundary_and_invalid_permission_are_enforced():
    svc = service()
    with pytest.raises(PermissionDenied): svc.create_role(USER, 'Unauthorized Role')
    svc.create_role(ADMIN, 'Operations User')
    with pytest.raises(ValidationError): svc.set_permission(ADMIN, 'Operations User', 'Sales Invoice', 'approve')
    with pytest.raises(ValidationError): svc.set_field_access(ADMIN, 'Operations User', 'Employee', 'salary', 'visible')


def test_system_role_cannot_be_deactivated():
    svc = service()
    svc.create_role(ADMIN, 'System Operator')
    # Mark as system through the company-local metadata table to exercise the guard.
    from velora.db.system import role_definition
    from sqlalchemy import update
    with svc.engine.begin() as c:
        c.execute(update(role_definition).where(role_definition.c.name == 'System Operator').values(is_system=True))
    with pytest.raises(ValidationError): svc.set_role_active(ADMIN, 'System Operator', False)


def test_install_role_catalogue_joins_transaction_and_preserves_local_policy(tmp_path, monkeypatch):
    from velora import db
    from velora.db.system import role_definition
    from sqlalchemy import select, update
    engine = create_engine(f'sqlite:///{tmp_path / "roles.db"}')
    svc = RoleAdministration(engine)
    monkeypatch.setattr(db, 'get_engine', lambda: engine)
    try:
        svc.create_role(ADMIN, 'Local Nurse', 'Local description')
        svc.set_role_active(ADMIN, 'Local Nurse', False)
        with db.transaction() as conn:
            conn.execute(update(role_definition).where(role_definition.c.name == 'Local Nurse').values(description='Local override'))
            assert svc.ensure_company_roles(ADMIN, {'Local Nurse': 'Default', 'Clinical Reader': 'Seed'}) == ['Clinical Reader']
            assert svc.ensure_company_roles(ADMIN, {'Clinical Reader': 'Other'}) == []
        assert svc.get_role(ADMIN, 'Local Nurse')['description'] == 'Local override'
        assert not svc.get_role(ADMIN, 'Local Nurse')['is_active']
        with pytest.raises(PermissionDenied):
            svc.ensure_company_roles(USER, {'Unauthorized Role': 'No'})
        with pytest.raises(RuntimeError):
            with db.transaction():
                svc.ensure_company_roles(ADMIN, {'Rollback Role': 'No partial install'})
                raise RuntimeError('abort install')
        with engine.connect() as conn:
            names = set(conn.execute(select(role_definition.c.name)).scalars())
        assert 'Rollback Role' not in names and 'Unauthorized Role' not in names
    finally:
        engine.dispose()
