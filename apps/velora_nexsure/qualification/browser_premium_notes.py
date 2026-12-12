"""Disposable SQLite developer-mode smoke test of the shipped, unchanged Desk.

Run from integrated root. No live customer data, no fresh frontend build.
"""
import json, os, socket, tempfile, threading, time
from pathlib import Path
from urllib.parse import quote
import velora, uvicorn
from velora.api import create_app
from playwright.sync_api import sync_playwright


def main():
    root=Path(__file__).resolve().parents[3]
    with tempfile.TemporaryDirectory(prefix='nexsure-browser-qa-') as d:
        velora.configure(db_url=f'sqlite:///{Path(d)/"qa.db"}',apps=['velora_nexsure'],developer_mode=True)
        velora.init();velora.migrate()
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(128);sock.setblocking(False)
        base=f'http://127.0.0.1:{sock.getsockname()[1]}/'
        server=uvicorn.Server(uvicorn.Config(create_app(auto_init=False,frontend_dist=str(root/'velora/desk')),log_level='error'))
        thread=threading.Thread(target=lambda:server.run(sockets=[sock]),daemon=True);thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.1)
            assert server.started
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
                page=browser.new_page(viewport={'width':1440,'height':900}); errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.add_init_script("localStorage.setItem('velora.session',JSON.stringify({user:'Administrator',roles:'System Manager'}))")
                page.goto(base+'#/app/'+quote('Premium Note'))
                new=page.get_by_role('button',name='New',exact=True);new.wait_for(timeout=15000);new.click()
                page.get_by_text('New Premium Note',exact=True).first.wait_for(timeout=15000)
                page.get_by_text('Note Type',exact=True).first.wait_for(timeout=15000)
                page.goto(base+'#/hub/ext-velora_nexsure-premium-notes')
                page.get_by_text('Issued original debit notes',exact=True).first.wait_for(timeout=15000)
                page.get_by_text('Issued return credit notes',exact=True).first.wait_for(timeout=15000)
                page.goto(base+'#/report/'+quote('Premium Note Register'))
                page.get_by_text('Premium Note Register',exact=True).first.wait_for(timeout=15000)
                page.get_by_role('button',name='Export to Excel').wait_for(timeout=15000)
                assert not errors,errors
                print(json.dumps(dict(mode='shipped Desk smoke, SQLite developer authentication',list_new_same_tab=True,form=True,hub=True,report=True,page_errors=errors)))
                browser.close()
        finally:
            server.should_exit=True;thread.join(10);sock.close();velora.shutdown()

if __name__=='__main__':main()
