#!/usr/bin/env python3
"""Local real Chromium test; synthetic SQLite only, never a live customer site."""
import argparse, json, os, socket, tempfile, threading, time
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--legacy-report-only',action='store_true',help='Diagnostic only; does not qualify current frontend')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(); out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    import uvicorn
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader
    from test_cash_transactions import setup_cash
    from velora_erp.finance import reconciliation_history as h, reconciliation_monitor as m
    from velora.api import create_app
    from velora import shutdown
    root=Path(__file__).resolve().parents[1]
    dist=root/'velora/desk' if args.legacy_report_only else root/'frontend/dist'
    if not (dist/'index.html').is_file(): raise SystemExit('No browser bundle; run npm ci and npm run build first.')
    with tempfile.TemporaryDirectory() as d:
        a,_,_=setup_cash(Path(d)); original=m.run
        m.run=lambda:[dict(scope='Receivables',account=a['1100'].name,basis='Operational balances',currency='NGN',source_balance=Decimal('125'),gl_balance=Decimal('100'),difference=Decimal('25'),status='Exception',detail='QUALIFICATION-SYNTHETIC')]
        sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(auto_init=False,frontend_dist=str(dist)),host='127.0.0.1',port=port,log_level='error'))
        # Reserve the port until Uvicorn takes ownership.
        sock.listen(128); sock.setblocking(False)
        t=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);t.start()
        try:
            snap=h.capture_now()
            for _ in range(100):
                if server.started:break
                time.sleep(.1)
            assert server.started,'Local qualification server failed to start'
            with sync_playwright() as p:
                options={'args':['--no-sandbox']} if os.geteuid()==0 else {}
                if os.environ.get('CHROMIUM_PATH'): options['executable_path']=os.environ['CHROMIUM_PATH']
                browser=p.chromium.launch(**options)
                page=browser.new_page(viewport={'width':1440,'height':1000});page.add_init_script("localStorage.setItem('velora.session',JSON.stringify({user:'Administrator',roles:'System Manager'}))")
                errors=[];page.on('pageerror',lambda e: errors.append(str(e)))
                base=f'http://127.0.0.1:{port}/'
                if not args.legacy_report_only:
                    page.goto(base+'#/financial-control');page.get_by_role('heading',name='Financial Control Centre',exact=True).wait_for(timeout=20000)
                    with page.expect_response(lambda r:'/api/erp/financial-control/run' in r.url and r.request.method=='POST') as response:
                        page.get_by_role('button',name='Run reconciliation now').click(timeout=20000)
                    assert response.value.ok
                    payload=response.value.json()['data']; assert payload['latest']['name']!=snap.name
                    with page.expect_popup() as popup:
                        page.get_by_role('link',name='Open captured report · Print / Excel').click()
                    page=popup.value; page.on('pageerror',lambda e: errors.append(str(e)))
                else:
                    page.goto(base+'#/report/Financial%20Control%20Snapshot%20History?snapshot='+quote(snap.name))
                page.get_by_text('QUALIFICATION-SYNTHETIC',exact=False).first.wait_for(timeout=20000)
                page.screenshot(path=str(out/'report-screen.png'),full_page=True)
                if not args.legacy_report_only:
                    page.evaluate('window.__qualificationPrinted = false; window.print = () => { window.__qualificationPrinted = true; }')
                    page.get_by_role('button',name='Print',exact=True).click(); assert page.evaluate('window.__qualificationPrinted')
                    with page.expect_download() as download: page.get_by_role('button',name='Export to Excel').click()
                    path=out/'captured-report.xlsx';download.value.save_as(str(path))
                    from openpyxl import load_workbook
                    assert any('QUALIFICATION-SYNTHETIC' in str(v) for s in load_workbook(path,read_only=True).worksheets for row in s.values for v in row)
                page.pdf(path=str(out/'captured-report.pdf'),format='A4',landscape=True,print_background=True)
                reader=PdfReader(out/'captured-report.pdf'); text=' '.join(x.extract_text() or '' for x in reader.pages)
                if 'QUALIFICATION-SYNTHETIC' not in text:
                    # pypdf can mis-map Type 3 font glyphs (e.g. the hyphen) to private-use code points;
                    # fall back to poppler's extractor, which honours the embedded ToUnicode map.
                    import shutil,subprocess
                    if shutil.which('pdftotext'):
                        text=subprocess.run(['pdftotext','-layout',str(out/'captured-report.pdf'),'-'],capture_output=True,text=True,check=False).stdout
                assert 'QUALIFICATION-SYNTHETIC' in text,'Printed evidence missing'
                if not args.legacy_report_only: assert not errors,errors
                result={'mode':'legacy diagnostic only' if args.legacy_report_only else 'fresh bundle','pdf_pages':len(reader.pages),'printed_marker':True,'page_errors':errors}
                (out/'browser-result.json').write_text(json.dumps(result,indent=2));print(result)
                browser.close()
        finally:
            server.should_exit=True;t.join(10);sock.close();m.run=original;shutdown()
if __name__=='__main__':main()
