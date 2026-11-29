"""YS UPLIFT Hub: server-rendered pages and durable, validated inquiries."""
from pathlib import Path
from datetime import date, datetime, timezone
from email.message import EmailMessage
from functools import wraps
from urllib.parse import urlparse, urlencode
from xml.sax.saxutils import escape as xml_escape
import csv, hashlib, hmac, json, os, re, secrets, smtplib, sqlite3, ssl, time, uuid
import click
from flask import Flask, abort, make_response, redirect, render_template, request, session, url_for
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.middleware.proxy_fix import ProxyFix

ROOT = Path(__file__).resolve().parent
PAGE_INFO = {
 'home': ('YS UPLIFT Hub | Youth Skills. Greater Opportunities.', 'YS UPLIFT Hub is a youth-focused initiative in Kigali, Rwanda, connecting practical skills, garment production and entrepreneurship with opportunities for young people.'),
 'about': ('About Us', 'Discover the purpose, vision, mission, values and leadership of YS UPLIFT Hub in Kigali, Rwanda.'),
 'programmes': ('Our Programmes', 'Explore a practical approach to tailoring, clothing design, garment production and youth entrepreneurship.'),
 'products': ('Products & Services', 'Explore garment inquiry categories for school uniforms, institutional uniforms, custom-made clothing and casual wear.'),
 'order': ('Place an Order', 'Request a garment or uniform quotation. Share quantities, design requirements and your preferred completion date.'),
 'impact': ('Our Impact', 'Learn about the intended contribution of YS UPLIFT Hub to practical skills, entrepreneurship and sustainable livelihoods.'),
 'partnerships': ('Partnerships', 'Discuss collaboration on youth empowerment, garment production, equipment support and market access.'),
 'news': ('News & Updates', 'Find verified announcements and updates from YS UPLIFT Hub.'),
 'contact': ('Contact Us', 'Contact YS UPLIFT Hub in Kigali, Rwanda by phone, email, WhatsApp or a secure inquiry form.'),
 'privacy': ('Privacy & Inquiry Information', 'Understand how inquiry details are stored, used and maintained.'),
 'credits': ('Photography Credits', 'Sources and licensing information for clearly labelled illustrative stock photography.'),
}
NAV = [('home','Home'),('about','About Us'),('programmes','Our Programmes'),('products','Products & Services'),('impact','Our Impact'),('partnerships','Partnerships'),('news','News & Updates'),('contact','Contact Us')]

COMMON_FIELDS = [
 {'name':'full_name','label':'Full name','required':True,'type':'text','max':120,'autocomplete':'name'},
 {'name':'phone','label':'Telephone number','required':True,'type':'tel','max':40,'autocomplete':'tel'},
]
EMAIL = {'name':'email','label':'Email address','required':False,'type':'email','max':254,'autocomplete':'email'}
FIELDS = {
 'order': COMMON_FIELDS + [
 {'name':'whatsapp','label':'WhatsApp number, if different','required':False,'type':'tel','max':40},
 EMAIL,
 {'name':'category','label':'Product category','required':True,'type':'select','max':80},
 {'name':'garment_type','label':'Garment or uniform type','required':True,'type':'text','max':160,'placeholder':'For example, a uniform shirt'},
 {'name':'quantity','label':'Quantity','required':True,'type':'number','max':8},
 {'name':'sizes','label':'Sizes or size information','required':False,'type':'textarea','max':1000,'placeholder':'Share sizes, measurements, or say you need guidance.'},
 {'name':'colour','label':'Preferred colour','required':False,'type':'text','max':120},
 {'name':'design','label':'Design requirements','required':True,'type':'textarea','max':3000,'placeholder':'Describe what you would like made.'},
 {'name':'instructions','label':'Additional instructions','required':False,'type':'textarea','max':3000},
 {'name':'preferred_date','label':'Preferred completion or delivery date','required':False,'type':'date','max':10},
 ],
 'contact': [COMMON_FIELDS[0], EMAIL | {'required':True}, COMMON_FIELDS[1] | {'required':False}, {'name':'subject','label':'Subject','required':True,'type':'text','max':160}, {'name':'message','label':'Your message','required':True,'type':'textarea','max':5000}],
 'partnership': [COMMON_FIELDS[0],{'name':'organization','label':'Organization','required':True,'type':'text','max':200,'autocomplete':'organization'},EMAIL | {'required':True},COMMON_FIELDS[1] | {'required':False},{'name':'interest','label':'Partnership interest','required':True,'type':'select','max':160},{'name':'message','label':'Your message','required':True,'type':'textarea','max':5000}]
}

def create_app(test_config=None):
 app = Flask(__name__)
 production = os.getenv('APP_ENV','development') == 'production'
 secret = os.getenv('SECRET_KEY','')
 if production and (len(secret)<32 or 'REPLACE_' in secret):
  raise RuntimeError('Set a strong SECRET_KEY before production startup.')
 site_url = os.getenv('SITE_URL','').rstrip('/')
 parsed_url=urlparse(site_url)
 if site_url and (parsed_url.scheme not in ['http','https'] or not parsed_url.netloc or parsed_url.path or parsed_url.query or parsed_url.fragment or parsed_url.username):
  raise RuntimeError('SITE_URL must be an origin without a path, credentials, query or fragment.')
 if production and (parsed_url.scheme!='https' or not parsed_url.hostname or 'YOUR_' in site_url):
  raise RuntimeError('Set SITE_URL to your real HTTPS domain before production startup.')
 app.config.update(SECRET_KEY=secret or secrets.token_hex(32), DATABASE=os.getenv('DATABASE_PATH',str(ROOT/'instance'/'inquiries.sqlite3')), MAX_CONTENT_LENGTH=32*1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=production, PERMANENT_SESSION_LIFETIME=3600, PRODUCTION=production, SITE_URL=site_url, SMTP_ENABLED=bool(os.getenv('SMTP_HOST')), NOTIFICATIONS=True)
 if test_config: app.config.update(test_config)
 if os.getenv('TRUST_PROXY')=='1': app.wsgi_app=ProxyFix(app.wsgi_app,x_for=1,x_proto=1,x_host=0)

 def read_data(name):
  return json.loads((ROOT/'content'/f'{name}.json').read_text(encoding='utf-8'))
 settings=read_data('settings'); pages=read_data('pages'); categories=read_data('categories')
 products=read_data('products'); news=read_data('news')
 if not re.fullmatch(r'[0-9]{8,15}',settings['whatsapp']): raise RuntimeError('WhatsApp must contain international digits only.')
 for item in settings['social_links']:
  if not str(item.get('url','')).startswith('https://'): raise RuntimeError('Social destinations must be HTTPS.')
 for item in products:
  if not re.fullmatch(r'[a-z0-9-]+',item['slug']): raise RuntimeError('Product slugs must be lowercase URL-safe names.')
  if item['category'] not in [c['slug'] for c in categories]: raise RuntimeError('Unknown product category.')
 def db():
  connection=sqlite3.connect(app.config['DATABASE'],timeout=10)
  connection.row_factory=sqlite3.Row
  connection.execute('PRAGMA foreign_keys=ON');connection.execute('PRAGMA busy_timeout=10000')
  return connection
 def init_db():
  path=Path(app.config['DATABASE']);path.parent.mkdir(parents=True,exist_ok=True)
  with db() as con:
   con.execute('PRAGMA journal_mode=WAL')
   con.executescript('''CREATE TABLE IF NOT EXISTS inquiries (id TEXT PRIMARY KEY, reference TEXT UNIQUE NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('order','contact','partnership')), payload TEXT NOT NULL, created_at INTEGER NOT NULL, notification_status TEXT NOT NULL DEFAULT 'pending'); CREATE INDEX IF NOT EXISTS inquiries_created ON inquiries(created_at); CREATE TABLE IF NOT EXISTS attempts (ip_hash TEXT NOT NULL, created_at INTEGER NOT NULL); CREATE INDEX IF NOT EXISTS attempts_time ON attempts(ip_hash,created_at);''')
  if os.name!='nt':path.chmod(0o600)
 init_db()
 serializer=URLSafeTimedSerializer(app.config['SECRET_KEY'],salt='inquiry-submission')
 def csrf():
  if 'csrf' not in session:session['csrf']=secrets.token_urlsafe(32)
  return session['csrf']
 def context():
  return dict(settings=settings,pages=pages,categories=categories,nav=NAV,year=date.today().year,csrf_token=csrf,category_name=lambda slug:next((c['name'] for c in categories if c['slug']==slug),slug),wa_url='https://wa.me/'+settings['whatsapp'],site_url=app.config['SITE_URL'])
 app.context_processor(context)

 @app.after_request
 def headers(response):
  response.headers['Content-Security-Policy']="default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'"
  response.headers['X-Content-Type-Options']='nosniff'
  response.headers['X-Frame-Options']='DENY'
  response.headers['Referrer-Policy']='strict-origin-when-cross-origin'
  response.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
  if app.config['PRODUCTION']:response.headers['Strict-Transport-Security']='max-age=31536000'
  if request.path.startswith(('/order','/contact','/partnership','/confirmation')) or request.method=='POST':response.headers['Cache-Control']='no-store'
  return response
 def render_page(template,page,**kwargs):
  custom_title=kwargs.pop('title','YS UPLIFT Hub');custom_description=kwargs.pop('description','Youth Skills. Greater Opportunities.')
  title,description=PAGE_INFO.get(page,(custom_title,custom_description))
  if page!='home':title+=' | YS UPLIFT Hub'
  return render_template(template,active=page,title=title,description=description,canonical=app.config['SITE_URL']+request.path if app.config['SITE_URL'] else '',**kwargs)
 @app.get('/')
 def home(): return render_page('home.html','home',products=[p for p in products if p['visible']][:3])
 for page in ['about','programmes','impact','news','privacy','credits']:
  def view(page=page):return render_page(page+'.html',page,articles=[a for a in news if a.get('published')],credits=read_data('image-credits'))
  app.add_url_rule('/'+page,endpoint=page,view_func=view)
 @app.get('/products')
 def catalogue():
  selected=request.args.get('category','')
  if selected and selected not in [c['slug'] for c in categories]:abort(404)
  return render_page('products.html','products',products=[p for p in products if p['visible'] and (not selected or p['category']==selected)],selected=selected)
 @app.get('/products/<slug>')
 def product_detail(slug):
  product=next((p for p in products if p['slug']==slug and p['visible']),None)
  if not product:abort(404)
  return render_page('product.html','product',product=product,title=product['name'],description=product['description'])
 @app.get('/news/<slug>')
 def article(slug):
  article=next((a for a in news if a['slug']==slug and a.get('published')),None)
  demo=slug=='article-layout-preview'
  if demo:article=read_data('news-demo')
  if not article:abort(404)
  return render_page('article.html','article',article=article,demo=demo,noindex=demo,title=article['title'],description=article['excerpt'])

 def valid(kind,values):
  errors={};clean={}
  for field in FIELDS[kind]:
   name=field['name'];value=values.get(name,'').strip();clean[name]=value
   if field['required'] and not value:errors[name]='Please enter '+field['label'].lower()+'.'
   elif len(value)>field['max']:errors[name]=f"Please use no more than {field['max']} characters."
   elif any(ord(c)<32 and c not in '\n\r\t' for c in value):errors[name]='Please remove unsupported control characters.'
   elif value:
    if field['type']=='email' and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value):errors[name]='Enter a valid email address.'
    if field['type']=='tel' and (not re.fullmatch(r'[+0-9() .-]{7,40}',value) or len(re.sub(r'\D','',value))<7):errors[name]='Enter a valid phone number, including a country code where possible.'
    if name=='quantity' and (not value.isdigit() or not 1<=int(value)<=100000):errors[name]='Enter a whole number between 1 and 100,000.'
    if name=='preferred_date':
     try:
      if date.fromisoformat(value)<date.today():errors[name]='Choose today or a future date. Availability is confirmed separately.'
     except ValueError:errors[name]='Enter a valid date.'
    if name=='category' and value not in [c['slug'] for c in categories]:errors[name]='Choose one of the listed categories.'
    if name=='interest' and value not in pages['collaboration']:errors[name]='Choose one of the listed partnership interests.'
  if values.get('consent')!='yes':errors['consent']='Please acknowledge how we will use your inquiry information.'
  return clean,errors

 def send_notification(row):
  if not app.config['SMTP_ENABLED']:return False
  msg=EmailMessage();msg['Subject']=f"YS UPLIFT Hub: {row['kind']} inquiry {row['reference']}";msg['From']=os.getenv('SMTP_FROM') or os.getenv('SMTP_USERNAME');msg['To']=settings['email']
  payload=json.loads(row['payload'])
  if payload.get('email'):msg['Reply-To']=payload['email']
  msg.set_content('An inquiry has been stored. Reference: '+row['reference']+'\nType: '+row['kind']+'\n\n'+'\n'.join(f'{k}: {v}' for k,v in payload.items())+'\n\nRespond to the customer to confirm scope, price and availability. This is not a confirmed order.')
  host=os.getenv('SMTP_HOST');port=int(os.getenv('SMTP_PORT','587'));security=os.getenv('SMTP_SECURITY','starttls');ctx=ssl.create_default_context()
  if security=='ssl':server=smtplib.SMTP_SSL(host,port,timeout=10,context=ctx)
  elif security=='starttls':
   server=smtplib.SMTP(host,port,timeout=10);server.ehlo();server.starttls(context=ctx);server.ehlo()
  else:raise RuntimeError('SMTP must use ssl or starttls.')
  with server:
   if os.getenv('SMTP_USERNAME'):server.login(os.getenv('SMTP_USERNAME'),os.getenv('SMTP_PASSWORD',''))
   server.send_message(msg)
  return True
 def notify(row):
  if not app.config['NOTIFICATIONS']:return
  try:
   sent=send_notification(row)
   with db() as con:con.execute('UPDATE inquiries SET notification_status=? WHERE id=?',('sent' if sent else 'pending',row['id']))
  except Exception:
   app.logger.warning('Inquiry notification could not be delivered; stored record remains available.')

 def inquiry(kind,page):
  values={};errors={};global_error='';status=200
  submission_id=serializer.dumps({'id':str(uuid.uuid4()),'kind':kind})
  if request.method=='GET' and kind=='order':
   product=next((p for p in products if p['slug']==request.args.get('product') and p['visible']),None)
   if product:values={'category':product['category'],'garment_type':product['name']}
  if request.method=='POST':
   values=request.form.to_dict();submission_id=values.get('submission_id','')
   if not hmac.compare_digest(values.get('csrf_token',''),session.get('csrf','')) or not session.get('csrf'):abort(400)
   try:
    token=serializer.loads(submission_id,max_age=3600)
    if not isinstance(token,dict) or token.get('kind')!=kind:raise BadSignature('Invalid inquiry type')
    record_id=token['id']
   except (BadSignature,SignatureExpired,KeyError):
    global_error='This form has expired. Please review your details and submit again.';status=400;submission_id=serializer.dumps({'id':str(uuid.uuid4()),'kind':kind});record_id=None
   if record_id:
    try:
     with db() as con:
      existing=con.execute('SELECT * FROM inquiries WHERE id=? AND kind=?',(record_id,kind)).fetchone()
     if existing:
      session['receipt']={'reference':existing['reference'],'kind':kind};return redirect(url_for('confirmation')+'#main',code=303)
     if values.get('website','').strip():
      global_error='We could not process this inquiry. Please contact us by phone or email.';status=400
     else:
      now=int(time.time());ip_hash=hmac.new(app.config['SECRET_KEY'].encode(),(request.remote_addr or 'unknown').encode(),hashlib.sha256).hexdigest()
      con=db()
      try:
       con.execute('BEGIN IMMEDIATE');con.execute('DELETE FROM attempts WHERE created_at < ?',(now-900,))
       count=con.execute('SELECT COUNT(*) FROM attempts WHERE ip_hash=?',(ip_hash,)).fetchone()[0]
       con.execute('INSERT INTO attempts VALUES (?,?)',(ip_hash,now));con.commit()
      finally:con.close()
      if count>=8:global_error='Too many attempts. Please wait 15 minutes or contact us directly.';status=429
      else:
       clean,errors=valid(kind,values)
       if errors:status=422
       else:
        reference='YS-'+date.today().strftime('%y%m%d')+'-'+secrets.token_hex(4).upper()
        with db() as con:
         con.execute('INSERT OR IGNORE INTO inquiries(id,reference,kind,payload,created_at) VALUES (?,?,?,?,?)',(record_id,reference,kind,json.dumps(clean),now))
         stored=con.execute('SELECT * FROM inquiries WHERE id=?',(record_id,)).fetchone()
        # Database commit has succeeded before either confirmation or email.
        notify(stored)
        session['receipt']={'reference':stored['reference'],'kind':kind}
        return redirect(url_for('confirmation')+'#main',code=303)
    except (sqlite3.Error,OSError):
     app.logger.error('Inquiry storage unavailable.')
     global_error='Your inquiry could not be saved. Please try again later or contact us directly. No receipt has been issued.';status=503
  return render_page(page+'.html',page,form_kind=kind,fields=FIELDS[kind],values=values,errors=errors,global_error=global_error,submission_id=submission_id),status
 @app.route('/order',methods=['GET','POST'])
 def order():return inquiry('order','order')
 @app.route('/contact',methods=['GET','POST'])
 def contact():return inquiry('contact','contact')
 @app.route('/partnerships',methods=['GET','POST'])
 def partnerships():return inquiry('partnership','partnerships')
 @app.get('/confirmation')
 def confirmation():
  receipt=session.get('receipt')
  if not receipt:abort(404)
  return render_page('confirmation.html','confirmation',receipt=receipt,title='Inquiry stored',description='Your inquiry has been stored with a reference number.',noindex=True)
 @app.get('/robots.txt')
 def robots():
  body='User-agent: *\n'+('Allow: /\nDisallow: /confirmation\nDisallow: /news/article-layout-preview\n' if app.config['SITE_URL'] else 'Disallow: /\n')
  if app.config['SITE_URL']:body+='Sitemap: '+app.config['SITE_URL']+'/sitemap.xml\n'
  return app.response_class(body,mimetype='text/plain')
 @app.get('/sitemap.xml')
 def sitemap():
  paths=['/']+['/'+p for p in PAGE_INFO if p!='home']+['/products/'+p['slug'] for p in products if p['visible']]+['/news/'+a['slug'] for a in news if a.get('published')]
  # Never fabricate a production origin when SITE_URL has not been configured.
  base=app.config['SITE_URL'];urls=''.join('<url><loc>'+xml_escape(base+p)+'</loc></url>' for p in paths) if base else ''
  return app.response_class('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+urls+'</urlset>',mimetype='application/xml')
 @app.get('/health')
 def health():return {'status':'ok'},200
 for code in [400,404,413,429,500]:
  def error_handler(error,code=code):return render_page('error.html','error',code=code,title='Request unavailable',description='Please try again or contact YS UPLIFT Hub.',noindex=True),code
  app.register_error_handler(code,error_handler)

 @app.cli.command('init-db')
 def initialize():init_db();click.echo('Database initialized.')
 @app.cli.command('inquiries')
 @click.option('--kind',type=click.Choice(['order','contact','partnership']))
 @click.option('--limit',type=click.IntRange(1,500),default=50)
 def list_inquiries(kind,limit):
  """Authorized terminal access only. Never expose this command over HTTP."""
  with db() as con:
   rows=con.execute('SELECT * FROM inquiries '+('WHERE kind=? ' if kind else '')+'ORDER BY created_at DESC LIMIT ?',((kind,limit) if kind else (limit,))).fetchall()
  for row in rows:click.echo(json.dumps(dict(row),ensure_ascii=False))
 @app.cli.command('export-inquiries')
 @click.argument('destination',type=click.Path())
 def export_inquiries(destination):
  """Export private records on your own deployment. Guard the output file."""
  with db() as con:rows=con.execute('SELECT * FROM inquiries ORDER BY created_at DESC').fetchall()
  with open(destination,'w',newline='',encoding='utf-8') as out:
   writer=csv.writer(out);writer.writerow(['reference','kind','created_at_utc','notification_status','details_json'])
   for row in rows:
    # JSON begins with '{' and cannot be interpreted as a spreadsheet formula.
    writer.writerow([row['reference'],row['kind'],datetime.fromtimestamp(row['created_at'],timezone.utc).isoformat(),row['notification_status'],row['payload']])
  if os.name!='nt':Path(destination).chmod(0o600)
  click.echo('Private inquiry export written. Do not publish or commit it.')
 @app.cli.command('retry-notifications')
 def retry_notifications():
  with db() as con:rows=con.execute("SELECT * FROM inquiries WHERE notification_status='pending' ORDER BY created_at LIMIT 100").fetchall()
  for row in rows:notify(row)
  click.echo('Notification retry finished; inspect pending status before claiming delivery.')
 @app.cli.command('purge-old-inquiries')
 @click.option('--confirm',is_flag=True)
 def purge_old(confirm):
  if not confirm:raise click.ClickException('Use --confirm only after reviewing the retention policy and backups.')
  cutoff=int(time.time())-int(settings['privacy_retention_days'])*86400
  with db() as con:
   deleted=con.execute('DELETE FROM inquiries WHERE created_at < ?',(cutoff,)).rowcount;con.execute('DELETE FROM attempts WHERE created_at < ?',(int(time.time())-900,))
  click.echo(f'Deleted {deleted} expired inquiries. Review and expire backups separately.')
 @app.cli.command('backup-db')
 @click.argument('destination',type=click.Path())
 def backup_database(destination):
  with db() as source,sqlite3.connect(destination) as target:source.backup(target)
  if os.name!='nt':Path(destination).chmod(0o600)
  click.echo('Database backup written. Keep it private and encrypted on your deployment.')
 return app

if __name__ == '__main__':
 create_app().run(host='127.0.0.1',port=int(os.getenv('PORT','5000')),debug=False)
