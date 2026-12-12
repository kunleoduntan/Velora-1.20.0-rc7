from pathlib import Path
from types import SimpleNamespace
import pytest
from velora import apps
from velora.workspace import WorkspaceError


def test_legacy_apps_are_qa_only():
    root=Path(__file__).resolve().parents[1]
    for name in ('velora_demo','velora_accounts'):
        assert not (root/'apps'/name).exists()
        assert (root/'tests/fixtures/legacy_apps'/name/name/'__init__.py').exists()
    for name in ('velora_erp','velora_projectone','velora_admin','velora_governance'):
        assert not set(apps._requires(name)) & {'velora_demo','velora_accounts'}


def test_every_group_member_must_be_available():
    ws=SimpleNamespace(apps=lambda:['primary'])
    with pytest.raises(WorkspaceError,match='missing_partner'):
        apps.install_app(ws,None,'primary',together=['missing_partner'])


def test_partner_requirement_is_checked(monkeypatch):
    from contextlib import nullcontext
    monkeypatch.setattr(apps.site_mod,'use',lambda site:nullcontext())
    monkeypatch.setattr(apps.schema,'ensure_system_tables',lambda:None)
    monkeypatch.setattr(apps,'_hooks',lambda app:SimpleNamespace(required_velora='<0.1' if app=='partner' else '>=1'))
    ws=SimpleNamespace(apps=lambda:['primary','partner'],activate=lambda:None)
    site=SimpleNamespace(installed_apps=lambda:[])
    with pytest.raises(WorkspaceError,match='partner requires Velora'):
        apps.install_app(ws,site,'primary',together=['partner'])
