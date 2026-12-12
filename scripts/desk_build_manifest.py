#!/usr/bin/env python3
"""Bind a published Desk to its build inputs and exact assets (not a signature or QA certificate)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from verify_visual_desk import verify

ROOT = Path(__file__).resolve().parents[1]
NAME = 'desk-build-manifest.json'
SKIP = {'node_modules', 'dist', 'build', '__pycache__', '.git', '.pytest_cache', 'coverage', '.vite'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def files(root, directory, suffixes=None, exclude_build=True):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Invalid source or assets directory: {directory}")
    result = {}
    for base, dirs, names in os.walk(directory):
        dirs[:] = sorted(d for d in dirs if not exclude_build or (d not in SKIP and not d.endswith('.egg-info')))
        for d in dirs:
            if (Path(base)/d).is_symlink():
                raise ValueError('Symlink in Desk inputs or assets')
        for name in sorted(names):
            p = Path(base)/name
            if suffixes is not None and p.suffix not in suffixes:
                continue
            if p.is_symlink() or not p.is_file():
                raise ValueError(f'Invalid Desk input or asset: {p.relative_to(root)}')
            result[p.relative_to(root).as_posix()] = digest(p)
    return result


def inputs(root):
    result = files(root, root/'frontend')
    for required in ('frontend/package.json', 'frontend/package-lock.json', 'frontend/index.html', 'frontend/vite.config.ts'):
        if required not in result:
            raise ValueError(f'Missing build input: {required}')
    for name in ('scripts/build-desk.sh', 'scripts/compile-doctype-scripts.cjs', 'scripts/publish_qualified_desk.py', 'scripts/desk_build_manifest.py', 'scripts/verify_visual_desk.py', 'scripts/release_gate.sh'):
        result[name] = digest(root/name)
    # Native scripts are served separately from the React bundle; bind them too,
    # including compiled DocType-local TypeScript outputs.
    for name in ('apps', 'velora_notify', 'velora_search'):
        if not (root/name).is_dir():
            raise ValueError(f'Missing native source directory: {name}')
        result.update(files(root, root/name, {'.js', '.ts', '.tsx', '.mjs', '.cjs', '.css'}))
    return result


def assets(root):
    desk = root/'velora/desk'
    if desk.is_symlink():
        raise ValueError('Desk directory is a symlink')
    verify(desk)
    return files(desk, desk, exclude_build=False)


def record(root):
    # Called only after successful build, typecheck and asset publication.
    if os.environ.get('VELORA_ASSET_BASE', '/') not in ('', '/'):
        raise ValueError('Prebuilt installer supports only root-relative asset builds')
    # Independently ensure publication corresponds to the freshly produced dist.
    published = assets(root)
    dist = root/'frontend/dist'
    if files(dist, dist, exclude_build=False) != published:
        raise ValueError('Published Desk does not match frontend/dist')
    result = {'schema': 1, 'kind': 'build-integrity-only', 'asset_base': '/',
              'node': subprocess.check_output(['node', '--version'], text=True).strip(),
              'npm': subprocess.check_output(['npm', '--version'], text=True).strip(),
              'inputs_sha256': inputs(root), 'assets_sha256': published}
    with tempfile.NamedTemporaryFile(mode='w', dir=root, prefix='.desk-build-', delete=False) as f:
        tmp = Path(f.name)
        json.dump(result, f, sort_keys=True, indent=2)
        f.write('\n')
    try:
        # Installer stages as a separate account; record contains hashes, not secrets.
        tmp.chmod(0o644)
        os.replace(tmp, root/NAME)
    finally:
        tmp.unlink(missing_ok=True)
    return result


def validate(root):
    path = root/NAME
    if not path.is_file() or path.is_symlink():
        raise ValueError('No verified prebuilt Desk manifest; run scripts/build-desk.sh on a build host first')
    data = json.loads(path.read_text())
    if data.get('schema') != 1 or data.get('kind') != 'build-integrity-only' or data.get('asset_base') != '/':
        raise ValueError('Unsupported Desk build manifest')
    if data.get('inputs_sha256') != inputs(root):
        raise ValueError('Desk build inputs have changed; rebuild before installation')
    if data.get('assets_sha256') != assets(root):
        raise ValueError('Compiled Desk assets differ from build manifest')
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('record', 'verify'))
    p.add_argument('--root', type=Path, default=ROOT)
    a = p.parse_args()
    try:
        data = record(a.root.resolve()) if a.action == 'record' else validate(a.root.resolve())
    except (ValueError, OSError, TypeError, AttributeError, KeyError, subprocess.CalledProcessError) as e:
        p.exit(1, f'Desk verification failed: {e}\n')
    print(f"Desk build integrity verified: {len(data['assets_sha256'])} assets; full release qualification is separate.")


if __name__ == '__main__':
    main()
