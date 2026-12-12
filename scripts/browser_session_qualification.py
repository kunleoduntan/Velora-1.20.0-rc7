#!/usr/bin/env python3
"""Browser reload qualification with a real cookie-backed, disposable SQLite platform.
Legacy diagnostic reproduces the old bundle's symptom; it never qualifies source.
"""
import argparse
import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright
import uvicorn
from velora.api import create_app
from velora.controlplane import ControlPlane
from velora.scaffold import new_app, new_doctype
from velora.workspace import Workspace


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--legacy-diagnostic', action='store_true')
    args = p.parse_args()
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[1]
    dist = root / ('velora/desk' if args.legacy_diagnostic else 'frontend/dist')
    if not (dist / 'index.html').is_file():
        raise SystemExit('Fresh Desk bundle required for session qualification.')
    # Synthetic workspace only; no existing customer account or database is used.
    with tempfile.TemporaryDirectory(prefix='velora-session-qa-') as tmp:
        ws = Workspace.create(Path(tmp) / 'ws')
        ar = new_app(ws.apps_dir, 'sessionqa', module='Session QA')
        ws.register_app('sessionqa')
        new_doctype(ar, 'sessionqa', 'Session QA Record', module='Session QA')
        password = 'QA synthetic secure password 123!'
        plane = ControlPlane.create(ws, admin_email='root@example.test', admin_password=password)
        plane.registry.create_tenant('QA Tenant')
        a = plane.provisioning.provision_company('QA Tenant', 'QA Company A', apps=['sessionqa'])['id']
        b = plane.provisioning.provision_company('QA Tenant', 'QA Company B', apps=['sessionqa'])['id']
        email = 'qa@example.test'
        plane.identity.create_user(email, 'QA User', password)
        for cid in (a, b): plane.identity.grant(email, cid, ['System Manager'])
        sock = socket.socket(); sock.bind(('127.0.0.1', 0)); sock.listen(128); sock.setblocking(False)
        base = f'http://127.0.0.1:{sock.getsockname()[1]}'
        server = uvicorn.Server(uvicorn.Config(create_app(auto_init=False, workspace=ws, plane=plane, frontend_dist=str(dist)), log_level='error'))
        t = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True); t.start()
        try:
            for _ in range(150):
                if server.started: break
                time.sleep(.1)
            assert server.started
            with sync_playwright() as pw:
                options = {'args': ['--no-sandbox']} if os.geteuid() == 0 else {}
                if os.environ.get('CHROMIUM_PATH'): options['executable_path'] = os.environ['CHROMIUM_PATH']
                browser = pw.chromium.launch(**options)
                ctx = browser.new_context()
                # Set actual HttpOnly cookie via backend; no password stored in Desk.
                assert ctx.request.post(base+'/api/auth/login', data={'email': email, 'password': password}).ok
                assert ctx.request.post(base+'/api/auth/switch-company', data={'company_id': a}, headers={'X-Velora-Request':'1'}).ok
                page = ctx.new_page()
                page.add_init_script('''window.__loginSeen = false;
                    new MutationObserver(() => { if (document.querySelector('.login-screen')) window.__loginSeen = true; }).observe(document, {childList:true,subtree:true});''')
                # Force a sufficiently slow /me response to expose the original race.
                def slow(route):
                    response = route.fetch(); time.sleep(1.0); route.fulfill(response=response)
                page.route('**/api/auth/me', slow)
                target = base + '/#/app/Session%20QA%20Record'
                page.goto(target)
                page.locator('.shell').wait_for(timeout=30000)
                assert page.evaluate("sessionStorage.getItem('velora.company')") == a
                # Another tab changes the server default; this tab's selection must win.
                assert ctx.request.post(base+'/api/auth/switch-company', data={'company_id': b}, headers={'X-Velora-Request':'1'}).ok
                page.reload(); page.locator('.shell').wait_for(timeout=30000)
                flashed = page.evaluate('window.__loginSeen')
                assert page.evaluate("sessionStorage.getItem('velora.company')") == a
                assert page.url == target
                result = {'mode': 'legacy diagnostic' if args.legacy_diagnostic else 'fresh build', 'login_flash_seen': flashed, 'same_company': True, 'same_route': True}
                if not args.legacy_diagnostic:
                    assert not flashed, 'Login was mounted before session verification'
                    page.unroute('**/api/auth/me')
                    ctx.clear_cookies(); page.reload()
                    page.locator('.login-screen').wait_for(timeout=30000)
                    assert page.evaluate("sessionStorage.getItem('velora.company')") is None
                    result['expired_cookie_requires_login'] = True
                (out/'browser-session-result.json').write_text(json.dumps(result, indent=2)); print(result)
                browser.close()
        finally:
            server.should_exit = True; t.join(10); sock.close(); plane.dispose()


if __name__ == '__main__': main()
