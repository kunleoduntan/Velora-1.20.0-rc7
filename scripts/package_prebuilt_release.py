#!/usr/bin/env python3
"""Create a portable source + built Desk archive, never include node_modules or runtime databases.
Use on a clean trusted extracted release tree, not a working server checkout.
"""
import argparse
import os
from pathlib import Path
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from desk_build_manifest import NAME, ROOT, SKIP, validate

SOURCE_DIRS = ('apps', 'deploy', 'docs', 'frontend', 'scripts', 'tests', 'velora', 'velora_notify', 'velora_search')
PRIVATE_SUFFIXES = {'.db', '.sqlite', '.sqlite3', '.pem', '.key', '.p12', '.pfx', '.pyc', '.pyo', '.zip', '.whl'}


def package(root, output):
    validate(root)
    output = output.resolve()
    if output.is_relative_to(root):
        raise ValueError('Output must be outside the source tree')
    if output.exists():
        raise ValueError('Output already exists; choose another filename')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='velora-package-', dir=output.parent) as temp:
        temp = Path(temp)
        archive = temp/'release.zip'
        with ZipFile(archive, 'w', ZIP_DEFLATED, compresslevel=6) as z:
            def add(p):
                if p.is_symlink() or not p.is_file():
                    raise ValueError(f'Invalid release file: {p.relative_to(root)}')
                # Do not silently ship local credentials or runtime data.
                if (p.name.startswith('.env') and p.name != '.env.example') or p.name in ('.npmrc', '.pypirc') or p.suffix.lower() in PRIVATE_SUFFIXES:
                    raise ValueError(f'Unexpected private/runtime file: {p.relative_to(root)}; use a clean source tree')
                z.write(p, root.name+'/'+p.relative_to(root).as_posix())
            for p in sorted(root.iterdir()):
                if p.is_file() and (p.name in ('.gitignore', 'pyproject.toml', NAME) or p.suffix in ('.md', '.txt', '.json')):
                    add(p)
            for directory in SOURCE_DIRS:
                if not (root/directory).is_dir() or (root/directory).is_symlink():
                    raise ValueError(f'Missing or invalid release directory: {directory}')
                for base, dirs, names in os.walk(root/directory):
                    dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.endswith('.egg-info') and d not in ('.venv', 'venv', 'workspace'))
                    if any((Path(base)/d).is_symlink() for d in dirs):
                        raise ValueError('Symlink in source tree')
                    for name in sorted(names):
                        if name.endswith(('.pyc', '.pyo')):
                            continue
                        add(Path(base)/name)
        # Revalidate what the recipient will actually extract, not merely the source tree.
        with ZipFile(archive) as z:
            if z.testzip() is not None:
                raise ValueError('Release archive failed CRC verification')
            z.extractall(temp/'verify')
        validate(temp/'verify'/root.name)
        # Keep the operation exclusive; never silently overwrite another release.
        os.link(archive, output)
    return output


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    a = p.parse_args()
    try:
        print('Prebuilt Desk integrity-verified archive:', package(ROOT, a.output))
    except (ValueError, OSError) as e:
        p.exit(1, f'Packaging failed: {e}\n')
