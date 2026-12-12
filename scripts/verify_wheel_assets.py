#!/usr/bin/env python3
"""Check that release wheels contain every DocType definition, registered report definition and local JS asset."""
import argparse
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def verify(directory):
    actual = {}
    guide_names = {"velora/static/tutorial.html", *(f"{p.name}/docs/CURRENT-USER-MANUAL.html" for p in (ROOT / "apps").iterdir() if (p / p.name).is_dir())}
    wheels = list(Path(directory).glob('*.whl'))
    if not wheels:
        raise SystemExit('No wheels to verify')
    for wheel in wheels:
        with ZipFile(wheel) as archive:
            if archive.testzip() is not None:
                raise SystemExit(f'Corrupt wheel: {wheel.name}')
            for name in archive.namelist():
                if name in guide_names or ('/doctype/' in name and name.endswith(('.js', '.json'))) or ('/report/' in name and name.endswith('.json') and Path(name).stem == Path(name).parent.name) or name in ('pmsone/public/operations_console.js', 'pmsone/public/operations_console.css', 'pmsone/hub_definitions.json'):
                    if name in actual:
                        raise SystemExit(f'Duplicate wheel asset: {name}')
                    actual[name] = archive.read(name)
    roots = [*(p / p.name for p in (ROOT / 'apps').iterdir() if (p / p.name).is_dir()), ROOT / 'velora_notify', ROOT / 'velora_search']
    counts = {'js': 0, 'json': 0, 'report': 0, 'pmsone_ui': 0}
    missing = []
    for root in roots:
        for p in root.rglob('*'):
            if 'doctype' in p.parts and p.suffix in ('.js', '.json'):
                counts[p.suffix[1:]] += 1
            elif 'report' in p.parts and p.suffix == '.json' and p.stem == p.parent.name:
                counts['report'] += 1
            elif p.relative_to(root.parent).as_posix() in ('pmsone/public/operations_console.js', 'pmsone/public/operations_console.css', 'pmsone/hub_definitions.json'):
                counts['pmsone_ui'] += 1
            else:
                continue
            name = p.relative_to(root.parent).as_posix()
            if actual.get(name) != p.read_bytes():
                missing.append(name)
    for name in sorted(guide_names):
        source = ROOT / name if name.startswith('velora/') else ROOT / 'apps' / name.split('/')[0] / name
        if not source.is_file() or actual.get(name) != source.read_bytes():
            missing.append(name)
    if missing:
        raise SystemExit('Missing or mismatched assets:\n' + '\n'.join(sorted(missing)))
    print(f'{len(wheels)} wheels verified: {counts["js"]} local JavaScript files and {counts["json"]} DocType JSON files and {counts["report"]} report definitions and {counts["pmsone_ui"]} PMSOne UI/hub assets and {len(guide_names)} current manuals match byte-for-byte.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wheel_directory')
    verify(parser.parse_args().wheel_directory)
