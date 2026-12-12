"""Synthetic Desk fixtures exercise integrity controls; they are not real React builds."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from desk_build_manifest import NAME, record, validate
from package_prebuilt_release import package


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path/'source'; root.mkdir()
    for directory in ('apps', 'deploy', 'docs', 'frontend', 'scripts', 'tests', 'velora', 'velora_notify', 'velora_search'):
        (root/directory).mkdir()
        (root/directory/'README.md').write_text(directory)
    (root/'pyproject.toml').write_text('[project]\nname="test"\n')
    for name in ('package.json', 'package-lock.json', 'index.html', 'vite.config.ts'):
        (root/'frontend'/name).write_text(name)
    (root/'frontend/src').mkdir(); (root/'frontend/src/App.tsx').write_text('original source')
    for name in ('build-desk.sh', 'compile-doctype-scripts.cjs', 'publish_qualified_desk.py', 'desk_build_manifest.py', 'verify_visual_desk.py', 'release_gate.sh'):
        shutil.copyfile(ROOT/'scripts'/name, root/'scripts'/name)
    (root/'apps/native.js').write_text('native script')
    desk = root/'velora/desk'; (desk/'assets').mkdir(parents=True)
    (desk/'index.html').write_text('<script src="/assets/main.js"></script>')
    (desk/'manifest.json').write_text(json.dumps({'index.html': {'isEntry': True, 'file': 'assets/main.js'}}))
    (desk/'assets/main.js').write_text('"#/visualisation/"; "Visualisation"; "/api/visualisation/company-layout";')
    shutil.copytree(desk, root/'frontend/dist')
    monkeypatch.delenv('VELORA_ASSET_BASE', raising=False)
    # Simulated version reporting only. No frontend compilation asserted.
    monkeypatch.setattr('desk_build_manifest.subprocess.check_output', lambda *a, **k: 'test-version\n')
    record(root)
    return root


def test_valid_bundle_and_packaging(source, tmp_path):
    assert len(validate(source)['assets_sha256']) == 3
    (source/'apps/.env.example').write_text('PUBLIC_URL=https://example.invalid')
    (source/'frontend/node_modules').mkdir()
    (source/'frontend/node_modules/cache.js').write_text('excluded')
    out = package(source, tmp_path/'release.zip')
    with ZipFile(out) as z:
        assert z.testzip() is None
        assert not any('node_modules/' in n or 'frontend/dist/' in n for n in z.namelist())
        assert f'source/{NAME}' in z.namelist()
        assert 'source/apps/.env.example' in z.namelist()
        assert 'source/velora/desk/assets/main.js' in z.namelist()
    with pytest.raises(ValueError, match='already exists'):
        package(source, out)


@pytest.mark.parametrize('name', ['frontend/src/App.tsx', 'frontend/package-lock.json', 'apps/native.js', 'scripts/build-desk.sh'])
def test_changed_inputs_rejected(source, name):
    (source/name).write_text('changed')
    with pytest.raises(ValueError, match='inputs have changed'):
        validate(source)


def test_extra_asset_rejected(source):
    (source/'velora/desk/assets/unexpected.js').write_text('unexpected')
    with pytest.raises(ValueError, match='assets differ'):
        validate(source)


def test_changed_asset_rejected(source):
    with (source/'velora/desk/assets/main.js').open('a') as f: f.write('changed')
    with pytest.raises(ValueError, match='assets differ'):
        validate(source)


def test_missing_asset_rejected(source):
    (source/'velora/desk/assets/main.js').unlink()
    with pytest.raises(ValueError, match='Missing or invalid'):
        validate(source)


def test_missing_manifest_rejected(source):
    (source/NAME).unlink()
    with pytest.raises(ValueError, match='No verified prebuilt Desk'):
        validate(source)


def test_mismatched_dist_cannot_be_recorded(source):
    (source/'frontend/dist/assets/main.js').write_text('different')
    with pytest.raises(ValueError, match='does not match'):
        record(source)


def test_symlink_asset_rejected(source):
    p = source/'velora/desk/assets/main.js'; p.unlink(); p.symlink_to(source/'frontend/dist/assets/main.js')
    with pytest.raises(ValueError):
        validate(source)


def test_packaging_rejects_local_secrets(source, tmp_path):
    (source/'apps/.env').write_text('fixture only')
    with pytest.raises(ValueError, match='private/runtime'):
        package(source, tmp_path/'release.zip')
    assert not (tmp_path/'release.zip').exists()


def test_prebuilt_installer_dry_run(source):
    r = subprocess.run(['bash', str(ROOT/'deploy/install.sh'), '--dry-run', '--email', 'a@b.co', '--source', str(source), '--prebuilt-desk'], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert 'no Node.js or npm required' in r.stdout
    assert 'npm ci; typecheck' not in r.stdout
    (source/'frontend/src/App.tsx').write_text('changed')
    r = subprocess.run(['bash', str(ROOT/'deploy/install.sh'), '--dry-run', '--email', 'a@b.co', '--source', str(source), '--prebuilt-desk'], capture_output=True, text=True)
    assert r.returncode != 0 and 'inputs have changed' in r.stderr
    assert 'System packages' not in r.stdout


def test_real_source_without_build_manifest_rejected():
    r = subprocess.run(['bash', str(ROOT/'deploy/install.sh'), '--dry-run', '--email', 'a@b.co', '--source', str(ROOT), '--prebuilt-desk'], capture_output=True, text=True)
    if not (ROOT/NAME).exists():
        assert r.returncode != 0 and 'No verified prebuilt Desk manifest' in r.stderr
    else:
        assert r.returncode == 0, r.stderr
