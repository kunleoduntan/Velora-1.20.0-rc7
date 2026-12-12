import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from verify_visual_desk import verify


def fixture_desk(tmp_path):
    (tmp_path / 'assets').mkdir()
    (tmp_path / 'index.html').write_text('<script src="/assets/index.js"></script>')
    (tmp_path / 'manifest.json').write_text(json.dumps({'index.html': {'file': 'assets/index.js', 'isEntry': True}}))
    (tmp_path / 'assets/index.js').write_text('"#/visualisation/"; "Visualisation"; "/api/visualisation/company-layout";')
    return tmp_path


def test_fresh_visual_desk(tmp_path):
    verify(fixture_desk(tmp_path))


def test_stale_desk_rejected(tmp_path):
    desk = fixture_desk(tmp_path)
    (desk / 'assets/index.js').write_text('old')
    with pytest.raises(ValueError, match='Stale Desk'):
        verify(desk)


def test_missing_asset_rejected(tmp_path):
    desk = fixture_desk(tmp_path)
    (desk / 'assets/index.js').unlink()
    with pytest.raises(ValueError, match='Missing or invalid'):
        verify(desk)


def test_invalid_manifest_dependency(tmp_path):
    desk = fixture_desk(tmp_path)
    (desk / 'manifest.json').write_text(json.dumps({'index.html': {'file': 'assets/index.js', 'isEntry': True, 'imports': ['missing']}}))
    with pytest.raises(ValueError, match='Missing manifest dependency'):
        verify(desk)


def test_repair_dry_run():
    r = subprocess.run(['bash', str(ROOT/'deploy/repair-desk.sh'), '--dry-run'], capture_output=True, text=True, check=True)
    assert 'build locked frontend' in r.stdout and 'roll back' in r.stdout


def test_local_installer_builds_first():
    r = subprocess.run(['bash', str(ROOT/'deploy/install.sh'), '--dry-run', '--email', 'a@b.co', '--source', str(ROOT)], capture_output=True, text=True, check=True)
    assert 'npm ci; typecheck; build; verify Desk; install compiled source and psycopg' in r.stdout


def test_local_source_rejects_auto_updates():
    r = subprocess.run(['bash', str(ROOT/'deploy/install.sh'), '--dry-run', '--email', 'a@b.co', '--source', str(ROOT), '--auto-update', 'daily'], capture_output=True, text=True)
    assert r.returncode and 'omit --auto-update' in r.stderr


def test_bundled_apps_local_install_is_explicit_and_builds_first():
    r = subprocess.run(['bash', str(ROOT/'deploy/install.sh'), '--dry-run', '--email', 'a@b.co', '--source', str(ROOT), '--bundled-apps'], capture_output=True, text=True, check=True)
    assert 'pmsone (no company activation)' in r.stdout
    assert r.stdout.index('npm ci; typecheck; build; verify Desk') < r.stdout.index('install bundled Python packages')
    r = subprocess.run(['bash', str(ROOT/'deploy/install.sh'), '--dry-run', '--email', 'a@b.co', '--bundled-apps'], capture_output=True, text=True)
    assert r.returncode == 2 and 'requires a local complete source' in r.stderr
