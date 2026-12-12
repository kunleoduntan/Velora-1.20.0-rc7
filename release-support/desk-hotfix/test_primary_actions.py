#!/usr/bin/env python3
"""Browser CSS fixture; tests the actual production stylesheet plus the overlay and the patched source stylesheet.
Not an end-to-end Desk, authenticated route, or Vite-build test."""
import json,re,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(sys.argv[1]).resolve(); sys.path.insert(0,str(root))
from velora.theme.engine import compile_theme
from velora.theme.color import contrast
meta=json.loads(Path(sys.argv[2]).read_text())
base=(root/'velora/desk/assets'/meta['base_css']).read_text()
over=(root/'velora/desk/assets'/meta['overlay']).read_text()
source=(root/'frontend/src/styles.css').read_text()
fixture='''<div class="list-page"><div class="ribbon" role="toolbar"><button class="rbtn primary" id="new"><svg class="icon" viewBox="0 0 16 16"><path d="M8 1v14M1 8h14" stroke="currentColor"/></svg><span>New</span></button><button class="rbtn" id="secondary">Import</button><button class="rbtn primary" id="disabled" disabled>Disabled</button></div></div><div class="form-view"><div class="ribbon"><button class="rbtn primary" id="save">Save</button></div></div>'''
# Use real server-generated theme tokens, not guessed colour combinations.
css=compile_theme({'font':'system'}).css
palettes=['','azure','teal','emerald','indigo','crimson','amber','slate']
variants=[('light','light'),('dark','dark'),('system','light'),('system','dark')]
def rgb(s):
    m=re.fullmatch(r'rgb\((\d+), (\d+), (\d+)\)',s)
    if not m: raise AssertionError(f'Expected opaque rgb colour, got {s}')
    return '#'+''.join(f'{int(x):02x}' for x in m.groups())
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1000,'height':500},reduced_motion='reduce')
    def set_fixture(styles):
        page.set_content('<html><head><style>'+styles+'</style><style>'+css+'</style></head><body>'+fixture+'</body></html>')
    def mode(palette,theme,scheme):
        page.emulate_media(color_scheme=scheme,reduced_motion='reduce')
        page.evaluate('([p,t])=>{const r=document.documentElement;r.dataset.theme=t;if(p)r.dataset.palette=p;else delete r.dataset.palette}',[palette,theme]);page.mouse.move(990,490)
    def read(id):
        return page.locator('#'+id).evaluate('e=>{const s=getComputedStyle(e);return {bg:s.backgroundColor,fg:s.color,img:s.backgroundImage,opacity:s.opacity,filter:s.filter,outline:s.outlineStyle,icon:e.querySelector(".icon")?getComputedStyle(e.querySelector(".icon")).color:null,disabled:e.disabled}}')
    set_fixture(base);mode('','light','light');before=read('new')
    print('BEFORE, stock list New:',json.dumps(before));assert before['bg']=='rgba(0, 0, 0, 0)' and before['opacity']=='1'
    results=[]
    for kind,styles in [('patched source',source),('prebuilt CSS + overlay',base+'\n'+over)]:
        set_fixture(styles)
        for pal in palettes:
            for theme,scheme in variants:
                mode(pal,theme,scheme)
                tag=f'{kind}/{pal or "company"}/{theme}-{scheme}'
                for id in ('new','save'):
                    page.mouse.move(990,490)
                    normal=read(id)
                    assert normal['bg']!='rgba(0, 0, 0, 0)' and normal['img']=='none' and normal['opacity']=='1',(tag,id,normal)
                    ratio=contrast(rgb(normal['fg']),rgb(normal['bg']))
                    assert ratio>=4.5,(tag,id,normal,ratio)
                    if id=='new':assert normal['icon']==normal['fg'],(tag,normal)
                    page.locator('#'+id).hover();hover=read(id)
                    hratio=contrast(rgb(hover['fg']),rgb(hover['bg']))
                    assert hover['img']=='none' and hover['filter']=='none' and hover['opacity']=='1' and hratio>=4.5,(tag,id,hover,hratio)
                    results.extend([(tag,id,'normal',ratio),(tag,id,'hover',hratio)])
                page.mouse.move(990,490)
                # Non-primary list controls retain the compact neutral style.
                assert read('secondary')['bg']=='rgba(0, 0, 0, 0)',(tag,read('secondary'))
                disabled=read('disabled');assert disabled['disabled'] and float(disabled['opacity'])<1,(tag,disabled)
                page.locator('#new').focus();page.keyboard.press('Tab');page.keyboard.press('Shift+Tab')
                assert read('new')['outline']=='solid',(tag,read('new'))
        print(f'PASS: {kind}: {len(palettes)*len(variants)} theme/palette combinations; 4 contrast checks each; neutral, disabled and keyboard focus checks passed.')
    print(f'PASS: {len(results)} normal/hover contrast checks; minimum {min(x[3] for x in results):.3f}:1 (required 4.5:1).')
    print('No authenticated Desk navigation or full React build is claimed.')
    browser.close()
