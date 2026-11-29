import hashlib, json, re, sqlite3, time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
import pytest
from app import create_app, ROOT

@pytest.fixture
def app(tmp_path):
 return create_app({'TESTING':True,'DATABASE':str(tmp_path/'test.sqlite3'),'SECRET_KEY':'test-secret-only-not-a-production-key','NOTIFICATIONS':False,'SITE_URL':'https://example.test'})
@pytest.fixture
def client(app):return app.test_client()
def hidden(response):
 text=response.get_data(as_text=True)
 return {name:re.search(r'name="'+name+r'" value="([^"]+)"',text).group(1) for name in ['csrf_token','submission_id']}
def body(client,path,kind='order'):
 fields=hidden(client.get(path))
 fields.update(full_name='Test Customer',phone='+250 700 000 000',consent='yes')
 if kind=='order':fields.update(category='school-uniforms',garment_type='Shirt',quantity='12',design='Plain navy design')
 if kind=='contact':fields.update(email='test@example.test',subject='Test inquiry',message='A general inquiry')
 if kind=='partnership':fields.update(email='test@example.test',organization='Test organization',interest='Equipment, fabric and materials support',message='Discussion only')
 return fields

@pytest.mark.parametrize('path',['/','/about','/programmes','/products','/order','/impact','/partnerships','/news','/contact','/privacy','/credits','/news/article-layout-preview','/products/school-uniform-enquiry','/products/institutional-uniform-enquiry','/products/custom-clothing-enquiry','/products/casual-wear-enquiry','/products/other-tailoring-enquiry'])
def test_pages(client,path):
 r=client.get(path);assert r.status_code==200
 text=r.get_data(as_text=True);assert '<h1>' in text;assert '<title>' in text and 'name="description"' in text
 assert '<script' not in text and 'javascript:' not in text and 'onerror=' not in text
 assert 'frame-ancestors' in r.headers['Content-Security-Policy']
 assert 'info.ysuplifthub@gmail.com' in text

@pytest.mark.parametrize('path,kind',[('/order','order'),('/contact','contact'),('/partnerships','partnership')])
def test_real_submission_and_idempotency(app,client,path,kind):
 data=body(client,path,kind);r=client.post(path,data=data);assert r.status_code==303
 receipt=client.get('/confirmation');assert receipt.status_code==200 and b'Your inquiry has been saved' in receipt.data
 with sqlite3.connect(app.config['DATABASE']) as con:
  rows=con.execute('SELECT kind,payload,notification_status FROM inquiries').fetchall()
 assert len(rows)==1 and rows[0][0]==kind and json.loads(rows[0][1])['full_name']=='Test Customer'
 assert rows[0][2]=='pending'
 assert client.post(path,data=data).status_code==303
 with sqlite3.connect(app.config['DATABASE']) as con:assert con.execute('SELECT COUNT(*) FROM inquiries').fetchone()[0]==1
 assert 'no-store' in receipt.headers['Cache-Control']

@pytest.mark.parametrize('name,value',[('full_name',''),('phone','abc'),('email','invalid@'),('quantity','0'),('quantity','3.2'),('category','unknown'),('design',''),('preferred_date','2000-01-01'),('preferred_date','not-a-date'),('consent','no'),('instructions','x'*3001)])
def test_validation(app,client,name,value):
 data=body(client,'/order');data[name]=value;r=client.post('/order',data=data)
 assert r.status_code==422 and b'Please review your inquiry' in r.data
 with sqlite3.connect(app.config['DATABASE']) as con:assert con.execute('SELECT COUNT(*) FROM inquiries').fetchone()[0]==0

def test_csrf_honeypot_rate(client):
 data=body(client,'/order');bad=data.copy();bad['csrf_token']='tampered'
 assert client.post('/order',data=bad).status_code==400
 bad=data.copy();bad['website']='spam';assert client.post('/order',data=bad).status_code==400
 bad=data.copy();bad['full_name']=''
 for _ in range(8):assert client.post('/order',data=bad).status_code==422
 assert client.post('/order',data=bad).status_code==429

def test_cross_kind_token(client):
 data=body(client,'/order');data.update(email='test@example.test',subject='hi',message='hi')
 assert client.post('/contact',data=data).status_code==400

def test_storage_error_not_success(app,client,tmp_path):
 data=body(client,'/order');app.config['DATABASE']=str(tmp_path)
 r=client.post('/order',data=data);assert r.status_code==503
 assert b'could not be saved' in r.data and b'Your inquiry has been saved' not in r.data
 assert client.get('/confirmation').status_code==404

def test_no_public_records(client):
 for path in ['/confirmation','/admin','/instance/inquiries.sqlite3','/content/settings.json','/inquiries','/products/unknown','/products?category=unknown']:
  assert client.get(path).status_code==404

def test_optional_order_fields(client):
 assert client.post('/order',data=body(client,'/order')).status_code==303

def test_optional_contact_phone(client):
 data=body(client,'/contact','contact');data['phone']='';assert client.post('/contact',data=data).status_code==303

def test_body_limit(client):
 assert client.post('/order',data={'garbage':'x'*40000}).status_code==413

def test_escape_user_content(client):
 data=body(client,'/order');data['full_name']='<img src=x onerror=alert(1)>';data['quantity']='0'
 r=client.post('/order',data=data)
 assert b'&lt;img' in r.data and b'<img src=x' not in r.data

def test_bad_token(client):
 data=body(client,'/order');data['submission_id']='not-signed'
 assert client.post('/order',data=data).status_code==400

def test_empty_submission(client):
 data=hidden(client.get('/order'));r=client.post('/order',data=data)
 assert r.status_code==422

def test_sitemap_and_robots(client):
 sitemap=client.get('/sitemap.xml').get_data(as_text=True)
 assert 'https://example.test/products/' in sitemap and 'article-layout-preview' not in sitemap
 assert 'Sitemap: https://example.test/sitemap.xml' in client.get('/robots.txt').get_data(as_text=True)

def test_seo_unique_and_news_empty(client):
 titles=[]
 for path in ['/','/about','/programmes','/products','/order','/impact','/partnerships','/news','/contact']:
  text=client.get(path).get_data(as_text=True);titles.append(re.search('<title>(.*?)</title>',text).group(1))
  assert 'rel="canonical"' in text and 'og:image' in text
 assert len(set(titles))==len(titles)
 assert b'No announcements published yet' in client.get('/news').data
 assert b'noindex, nofollow' in client.get('/news/article-layout-preview').data

def test_filters_and_prefill(client):
 for slug in ['school-uniforms','corporate-uniforms','custom-clothing','casual-wear','other-garments']:
  text=client.get('/products?category='+slug).get_data(as_text=True)
  assert text.count('<article class="product-card">')==1
 text=client.get('/order?product=school-uniform-enquiry').get_data(as_text=True)
 assert 'value="school-uniforms" selected' in text and 'value="School uniform enquiries"' in text

def test_cli_storage_export_backup(app,client,tmp_path):
 assert client.post('/order',data=body(client,'/order')).status_code==303
 runner=app.test_cli_runner();r=runner.invoke(args=['inquiries','--kind','order']);assert r.exit_code==0 and 'Test Customer' in r.output
 export=tmp_path/'private.csv';r=runner.invoke(args=['export-inquiries',str(export)]);assert r.exit_code==0 and 'Test Customer' in export.read_text()
 backup=tmp_path/'backup.sqlite3';assert runner.invoke(args=['backup-db',str(backup)]).exit_code==0
 with sqlite3.connect(backup) as con:assert con.execute('SELECT COUNT(*) FROM inquiries').fetchone()[0]==1

def test_retention(app,client):
 client.post('/order',data=body(client,'/order'))
 with sqlite3.connect(app.config['DATABASE']) as con:con.execute('UPDATE inquiries SET created_at=?',(int(time.time())-190*86400,))
 assert app.test_cli_runner().invoke(args=['purge-old-inquiries']).exit_code!=0
 assert app.test_cli_runner().invoke(args=['purge-old-inquiries','--confirm']).exit_code==0
 with sqlite3.connect(app.config['DATABASE']) as con:assert con.execute('SELECT COUNT(*) FROM inquiries').fetchone()[0]==0

def test_notification_failure_is_not_storage_failure(app,client,monkeypatch):
 import smtplib
 app.config.update(NOTIFICATIONS=True,SMTP_ENABLED=True)
 monkeypatch.setenv('SMTP_HOST','invalid.test');monkeypatch.setenv('SMTP_FROM','test@example.test')
 def fail(*args,**kwargs):raise OSError('test failure')
 monkeypatch.setattr(smtplib,'SMTP',fail)
 assert client.post('/order',data=body(client,'/order')).status_code==303
 with sqlite3.connect(app.config['DATABASE']) as con:assert con.execute('SELECT notification_status FROM inquiries').fetchone()[0]=='pending'

def test_development_not_indexed(tmp_path):
 app=create_app({'DATABASE':str(tmp_path/'db.sqlite3'),'TESTING':True,'SITE_URL':''})
 c=app.test_client();assert b'noindex, nofollow' in c.get('/').data and b'Disallow: /' in c.get('/robots.txt').data
 assert b'<loc>' not in c.get('/sitemap.xml').data

def test_production_requires_configuration(monkeypatch):
 monkeypatch.setenv('APP_ENV','production');monkeypatch.delenv('SECRET_KEY',raising=False)
 with pytest.raises(RuntimeError):create_app()
 monkeypatch.setenv('SECRET_KEY','a'*64);monkeypatch.delenv('SITE_URL',raising=False)
 with pytest.raises(RuntimeError):create_app()

def test_production_headers(monkeypatch,tmp_path):
 monkeypatch.setenv('APP_ENV','production');monkeypatch.setenv('SECRET_KEY','b'*64);monkeypatch.setenv('SITE_URL','https://example.test')
 a=create_app({'DATABASE':str(tmp_path/'db.sqlite3')});r=a.test_client().get('/order',base_url='https://example.test')
 assert 'Strict-Transport-Security' in r.headers
 assert 'Secure' in r.headers['Set-Cookie'] and 'HttpOnly' in r.headers['Set-Cookie'] and 'SameSite=Lax' in r.headers['Set-Cookie']

class LinkParser(HTMLParser):
 def __init__(self):super().__init__();self.links=[];self.images=[];self.labels=[];self.inputs=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='a':self.links.append(a.get('href',''))
  if tag=='img':self.images.append(a)
  if tag=='label':self.labels.append(a.get('for'))
  if tag in ['input','select','textarea'] and a.get('type')!='hidden':self.inputs.append(a.get('id'))

def test_all_internal_links_images_and_labels(client):
 paths=['/','/about','/programmes','/products','/order','/impact','/partnerships','/news','/contact','/privacy','/credits','/products/school-uniform-enquiry','/news/article-layout-preview']
 for path in paths:
  parser=LinkParser();parser.feed(client.get(path).get_data(as_text=True))
  for href in parser.links:
   if href.startswith('/'):
    assert client.get(href).status_code==200,(path,href)
   elif href.startswith('tel:'):assert href=='tel:+250794675333'
   elif href.startswith('mailto:'):assert href=='mailto:info.ysuplifthub@gmail.com'
   elif href.startswith('https://wa.me/'):assert urlparse(href).path=='/250794675333'
  for image in parser.images:
   assert image.get('alt') and client.get(image['src']).status_code==200
  assert all(input_id in parser.labels for input_id in parser.inputs)

def test_product_hide_and_data_structure():
 products=json.loads((ROOT/'content/products.json').read_text())
 for p in products:assert all(k in p for k in ['slug','visible','category','image','customization','demonstration'])
 assert json.loads((ROOT/'content/news.json').read_text())==[]
