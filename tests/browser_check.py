"""Responsive browser checks; launches a temporary loopback-only test server."""
from pathlib import Path
import json, os, re, threading, tempfile
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from app import create_app

BASE=Path(__file__).resolve().parents[1]
ARTIFACTS=Path(os.getenv('ARTIFACT_DIR',str(BASE/'test-artifacts')))
ARTIFACTS.mkdir(parents=True,exist_ok=True)
app=create_app({'DATABASE':str(ARTIFACTS/'browser-test.sqlite3'),'SECRET_KEY':'browser-test-secret-only','NOTIFICATIONS':False,'SITE_URL':'http://127.0.0.1','TESTING':True})
server=make_server('127.0.0.1',0,app);origin=f'http://127.0.0.1:{server.server_port}'
thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
pages=['/','/about','/programmes','/products','/order','/impact','/partnerships','/news','/contact','/privacy','/products/school-uniform-enquiry','/news/article-layout-preview']
report={'checks':[],'screenshots':[],'scope':'Chromium emulation, not physical devices or public deployment'}
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(headless=True)
  for width,height,label in [(1440,1080,'desktop'),(768,1024,'tablet'),(390,844,'mobile')]:
   context=browser.new_context(viewport={'width':width,'height':height},device_scale_factor=1)
   page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   for path in pages:
    response=page.goto(origin+path);assert response.status==200
    # Trigger lazy-loaded images before checking their decoded dimensions.
    page.evaluate('''async () => { const imgs = Array.from(document.images); imgs.forEach(i => i.loading = 'eager'); await Promise.all(imgs.map(i => i.decode().catch(() => {}))); }''')
    dimensions=page.evaluate('''() => ({width:innerWidth,scroll:document.documentElement.scrollWidth,broken:Array.from(document.images).filter(i => !i.complete || !i.naturalWidth).map(i=>i.src), h1:document.querySelectorAll('h1').length, clipped:Array.from(document.querySelectorAll('h1,h2,h3,p,button,label,.button')).filter(e => {const r=e.getBoundingClientRect();const s=getComputedStyle(e);return s.display!=='none' && r.width>0 && (r.right>innerWidth+1 || r.left < -1);}).map(e=>e.tagName+':'+e.textContent.slice(0,70))})''')
    assert dimensions['scroll']<=width,(label,path,dimensions)
    assert dimensions['h1']==1 and not dimensions['broken'] and not dimensions['clipped'],(label,path,dimensions)
    assert not errors,errors
    report['checks'].append({'viewport':label,'path':path,'status':200,'horizontal_overflow':False,'broken_images':0,'one_h1':True})
    selected=(label=='desktop' and path in pages[:9]) or (label=='mobile' and path in ['/','/order','/products']) or (label=='tablet' and path=='/') or (label=='desktop' and path=='/products/school-uniform-enquiry')
    if selected and os.getenv('SKIP_SCREENSHOTS')!='1':
     name=label+'-'+('home' if path=='/' else path.strip('/').replace('/','-'))+'.png'
     page.screenshot(path=str(ARTIFACTS/name),full_page=path!='/' or label=='mobile')
     report['screenshots'].append(name)
   if label in ['tablet','mobile']:
    page.goto(origin+'/');page.locator('.mobile-menu summary').click();assert page.locator('.mobile-menu').get_attribute('open')==''
    page.locator('.mobile-menu nav').get_by_role('link',name='About Us',exact=True).click();assert page.url==origin+'/about'
    report['checks'].append({'viewport':label,'mobile_navigation':'passed'})
   # Browser required-field validation and genuine submit/redirect flow.
   page.goto(origin+'/order');page.get_by_role('button',name='Submit Order Inquiry').click()
   assert page.url==origin+'/order'
   assert page.locator('#full_name').evaluate('(e)=>e.validity.valueMissing')
   page.fill('#full_name','Browser Test');page.fill('#phone','+250 700 000 000');page.select_option('#category','school-uniforms');page.fill('#garment_type','Shirt');page.fill('#quantity','10');page.fill('#design','Plain school uniform inquiry');page.check('#consent')
   page.get_by_role('button',name='Submit Order Inquiry').click();page.wait_for_url('**/confirmation#main')
   assert page.get_by_role('heading',name='Your inquiry has been saved.').is_visible()
   assert re.match(r'YS-\d{6}-[A-F0-9]{8}',page.locator('.reference').inner_text())
   report['checks'].append({'viewport':label,'order_browser_submission':'stored_and_confirmed','required_validation':'passed'})
   context.close()
  browser.close()
 report['result']='PASS'
finally:
 server.shutdown();thread.join(timeout=3)
 (ARTIFACTS/'browser-results.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'result':report.get('result'),'checks':len(report['checks']),'screenshots':len(report['screenshots'])}))
