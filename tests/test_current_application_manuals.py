"""Current guide routes, source metadata coverage, and safe runbook wiring."""
import ast
import html
import json
import re
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
APPS = ('velora_erp','velora_projectone','velora_admin','velora_governance','energyone','carematrix','pmsone')
TOKEN = re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|github_pat_[A-Za-z0-9_]{20,}')

@pytest.mark.parametrize('app', APPS)
def test_current_guide_is_complete_and_self_contained(app, monkeypatch):
    from velora.api.welcome import guide_file
    root = ROOT/'apps'/app/app
    monkeypatch.syspath_prepend(str(root.parent))
    page = root/'docs/CURRENT-USER-MANUAL.html'
    assert guide_file(app) == page
    text = page.read_text()
    assert not TOKEN.search(text)
    assert text.count('<script>') == 1
    assert 'name="viewport"' in text and '@media print' in text
    assert not re.findall(r'<(?:script|img)[^>]+src="(?!data:)[^"]+"', text)
    assert all(i in text for i in ('id="records"','id="reports"','id="acceptance"'))
    records = text.split('<section id="records">',1)[1].split('</section>',1)[0]
    reports = text.split('<section id="reports">',1)[1].split('</section>',1)[0]
    for p in root.rglob('*.json'):
        if p.parent.parent.name not in ('doctype','report'):continue
        j=json.loads(p.read_text()); name=j.get('name')
        if name:
            assert '<summary>'+html.escape(name) in (records if p.parent.parent.name=='doctype' else reports), (app,name)
    if app=='velora_governance':
        code=root/'governance/services/governance_report_catalog.py'
        catalog=next(ast.literal_eval(n.value) for n in ast.parse(code.read_text()).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='REPORTS' for t in n.targets))
        assert all('<summary>'+html.escape(d['title'])+'</summary>' in reports for d in catalog.values())


def test_framework_current_runbook_has_all_packages_and_no_secret():
    pages=(ROOT/'velora/static/tutorial.html', ROOT/'docs/server-installation.md')
    for p in pages:
        text=p.read_text()
        assert not TOKEN.search(text)
        assert 'scripts/desk_build_manifest.py verify' in text
        assert 'scripts/release_gate.sh' in text and '--prebuilt-desk' in text
        assert 'hr/doctype/employee/employee.json' in text
        assert 'git+https://${TOKEN}@' not in text
        assert all('subdirectory=apps/'+app in text for app in APPS)
