#!/usr/bin/env python3
"""Build all local wheels, verify packaged metadata/scripts, and smoke-test installation.
The diagnostic flag does not qualify the historical Desk. No production DB is used.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from verify_wheel_assets import verify
from publish_qualified_desk import hashes

ROOT = Path(__file__).resolve().parents[1]
APPS = ('carematrix', 'energyone', 'pmsone', 'velora_admin', 'velora_erp', 'velora_governance', 'velora_projectone')

def qualify(output, diagnostic=False):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    record_path = output / 'installation-result.json'
    record_path.unlink(missing_ok=True)
    if not diagnostic:
        dist, desk = ROOT / 'frontend/dist', ROOT / 'velora/desk'
        if not (dist / 'manifest.json').is_file() or hashes(dist) != hashes(desk):
            raise RuntimeError('Installed Desk does not match the freshly built Desk.')
    env = os.environ.copy()
    for key in ('PYTHONPATH', 'VELORA_WORKSPACE', 'VELORA_TEST_PG_URL', 'VELORA_ERP_TEST_PG_URL', 'VELORA_ADMIN_PASSWORD'):
        env.pop(key, None)
    with tempfile.TemporaryDirectory(prefix='velora-install-qa-') as directory:
        work = Path(directory)
        wheels = work / 'wheels'; wheels.mkdir()
        subprocess.run([sys.executable, '-m', 'pip', 'wheel', '--no-index', '--no-deps', '--no-build-isolation', '-w', str(wheels), str(ROOT), *[str(ROOT / 'apps' / app) for app in APPS]], cwd=work, env=env, check=True)
        artifacts = sorted(wheels.glob('*.whl'))
        if len(artifacts) != 1 + len(APPS):
            raise RuntimeError('Incomplete wheel set')
        verify(wheels)
        with ZipFile(next(wheels.glob('velora-*.whl'))) as archive:
            expected = hashes(ROOT / 'velora/desk')
            for filename, digest in expected.items():
                if hashlib.sha256(archive.read('velora/desk/' + filename)).hexdigest() != digest:
                    raise RuntimeError('Wheel Desk content mismatch: ' + filename)
        target = work / 'installed'
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-index', '--no-deps', '--target', str(target), *map(str, artifacts)], cwd=work, env=env, check=True)
        code = '''import importlib, pathlib, sys
sys.path.insert(0, sys.argv[1])
root = pathlib.Path(sys.argv[1]).resolve()
for name in ('velora', 'velora_notify', 'velora_search', 'carematrix', 'energyone', 'pmsone', 'velora_admin', 'velora_erp', 'velora_governance', 'velora_projectone'):
    module = importlib.import_module(name)
    assert pathlib.Path(module.__file__).resolve().is_relative_to(root), name
from velora.quickstart import quickstart
result = quickstart(sys.argv[2], email='qa@example.invalid', password=None, company='Disposable QA', sample=False, db='sqlite', log=lambda *a: None)
assert result['company'] and pathlib.Path(result['workspace']).is_dir()
from velora.workspace import Workspace
from velora.controlplane import ControlPlane
from velora import site as site_mod
from velora.meta.registry import registry
ws = Workspace(result['workspace'])
for app in ('velora_erp', 'velora_projectone', 'pmsone', 'carematrix', 'energyone', 'velora_admin', 'velora_governance'):
    ws.register_app(app)
plane = ControlPlane.open(ws)
try:
    tenant = plane.registry.create_tenant('Disposable PMSOne QA')
    for name, apps in [('Standalone Hotel', ['pmsone']), ('Integrated Hotel', ['velora_erp', 'velora_projectone', 'pmsone', 'carematrix', 'energyone', 'velora_admin', 'velora_governance'])]:
        company = plane.provisioning.provision_company(tenant['id'], name, apps=apps, db='sqlite')
        site = plane.router.site_for(company)
        with site_mod.use(site):
            site.load()
            assert set(apps).issubset(site.installed_apps())
            assert ('velora_erp' in site.installed_apps()) == ('velora_erp' in apps)
            assert registry.get('Hospitality Property').app == 'pmsone'
            from velora import db
            from velora.db.system import role_definition
            from sqlalchemy import select
            with db.transaction() as conn:
                roles = set(conn.execute(select(role_definition.c.name)).scalars())
            assert {'PMSOne Manager', 'PMSOne Front Desk', 'PMSOne Auditor'}.issubset(roles)
            if 'carematrix' in apps:
                from carematrix.capabilities import ROLES
                from energyone.setup import ENERGYONE_ROLES
                assert set(ROLES).issubset(roles)
                assert set(ENERGYONE_ROLES).issubset(roles)
finally:
    plane.dispose()
print('Installed-wheel imports, clean SQLite quickstart and standalone PMSOne and all-app integrated installation passed')
'''
        subprocess.run([sys.executable, '-I', '-c', code, str(target), str(work / 'workspace')], cwd=work, env=env, check=True)
        record = {'status': 'passed', 'mode': 'historical Desk diagnostic only' if diagnostic else 'fresh Desk installation smoke', 'wheels': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in artifacts}, 'limitations': 'Local wheel build, metadata/script and Desk byte comparison, installed imports, clean framework SQLite quickstart and standalone PMSOne and combined installation of all seven applications; not all workflows, upgrade, browser or production qualification.'}
        tmp = record_path.with_suffix('.tmp'); tmp.write_text(json.dumps(record, indent=2)); tmp.replace(record_path)
    print('Installation smoke passed; see', record_path)

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True)
    p.add_argument('--legacy-diagnostic-only', action='store_true')
    a = p.parse_args(); qualify(a.output, a.legacy_diagnostic_only)
