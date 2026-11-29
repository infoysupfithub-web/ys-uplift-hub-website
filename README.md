# YS UPLIFT Hub — official website source

**Youth Skills. Greater Opportunities.**

A complete, responsive corporate and garment-inquiry website built with Python, Flask, Jinja templates, CSS and a server-side SQLite database. All main pages, catalogue filters, product details and three inquiry forms work without JavaScript. This is not a static-only website: a Python host and persistent private database are required.

## 1. What's included

- Home, About Us, Our Programmes, Products & Services, Place an Order, Our Impact, Partnerships, News & Updates and Contact Us.
- Five clearly labelled demonstration garment-inquiry categories, category filtering, detail pages and inquiry prefilling.
- Genuine order, contact and partnership submissions with server validation, database storage, a reference receipt, optional email notifications and duplicate-submission protection.
- CSRF session protection, signed submission tokens, a honeypot, rate limiting, body-size limits, security headers and production-only secure cookies.
- The original supplied logo, an emblem favicon, local optimized WebP stock photographs and photography credits.
- Privacy information, unique titles and descriptions, Open Graph tags, configurable canonical URLs, robots.txt and a generated sitemap.
- Editable JSON content, reusable page and form templates, operator commands, automated tests and responsive browser checks.

## 2. Why this stack

There was no existing application to preserve. A server-rendered Flask application is proportionate to an inquiry-first website: it provides crawlable pages, accessible navigation, a genuine backend and minimal dependencies without an unnecessary shopping cart, JavaScript framework or dashboard. SQLite is appropriate for a single-instance, low-to-moderate-traffic first release **only when its storage is persistent and backed up**. It uses write-ahead logging and transactional writes.

For multiple replicas or more complex administration, move the inquiry repository to managed PostgreSQL/Supabase and implement authenticated, role-based administration. Do not expose a Supabase service-role key in client code. This release does not need Supabase credentials or make any external database claims.

## 3. Run locally

Use Python 3.12 or newer. From the extracted project folder:

```bash
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows PowerShell alternative:
# .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`. The local database is created in `instance/`. No email or cloud credentials are necessary to test real local storage. Development sessions use a random process secret unless you set SECRET_KEY; restarting the process then invalidates existing forms and receipts. Use a stable strong secret for any multi-process deployment.

Environment variables must be set in your terminal or hosting dashboard. `.env.example` is a reference; the app deliberately does not auto-load or serve an `.env` file. Never commit your real `.env`.

## 4. Production preparation and build

There is no separate frontend bundle: templates and CSS are served by the Python application.

```bash
python -m pip install -r requirements.txt
python -m compileall -q app.py
python -m flask --app app:create_app init-db
python -m gunicorn --config gunicorn.conf.py 'app:create_app()'
```

Set these **before** production startup:

| Variable | Purpose |
|---|---|
| APP_ENV | `production` |
| SECRET_KEY | Unique random secret, at least 32 characters; generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| SITE_URL | Confirmed public HTTPS origin, e.g. your purchased domain; no path or trailing slash |
| DATABASE_PATH | Absolute private path on persistent storage, outside public/static folders |
| TRUST_PROXY | `1` only behind exactly one trusted reverse proxy, with direct origin access restricted; otherwise `0` |

Production startup refuses a missing/placeholder secret or HTTPS origin. Public indexing is disabled until SITE_URL is set. HTTPS is essential: production session cookies will not work over plain HTTP.

The supplied Gunicorn configuration binds to loopback port 8000, supports PORT, uses two workers and has a 30-second timeout. This is intended for a Linux host with its own HTTPS reverse proxy. Do not enable Flask debug mode or use its development server for public hosting. Do not point a static host at the templates and expect forms to work.

## 5. Hosting and domain

**Recommended first-release hosting:** a managed Python VPS or a small Linux VPS with a provider-managed HTTPS reverse proxy, persistent disk, SSH/operator access and backups. Gunicorn runs on `127.0.0.1:8000`; the host's reverse proxy forwards the confirmed domain to that local service. Restrict the origin so visitors cannot bypass the proxy. Use a process supervisor such as systemd and a dedicated non-root service account. Keep database files private and owned by that account.

A managed Python application host is also suitable if it explicitly supports persistent private disk and its routing is configured for your app. Adapt the startup networking to that provider's documented requirements on your own deployment. Multiple instances must not use separate SQLite databases.

**Not recommended for this unchanged release:** Vercel serverless, Netlify static hosting or GitHub Pages. Their ordinary ephemeral/static deployments do not provide the persistent local inquiry database this application requires. Using Vercel later would require an external managed database and a deployment adaptation.

### Repository and launch sequence

1. Create a private Git repository. Add the extracted source; verify `.env`, `instance/*`, exports, backups and test artifacts are excluded.
2. Connect it through the host's repository integration, or deploy a specific commit over authorized SSH.
3. Select Python 3.12+, install `requirements.txt`, configure environment variables and a persistent private database location.
4. Configure the supervisor startup command above and the host's HTTPS reverse proxy. Confirm `/health` responds.
5. Obtain the provider's actual DNS instructions. At your registrar, configure the required A/AAAA or CNAME records; do not guess provider IPs. Add the domain to your host and provision TLS.
6. Set SITE_URL to that exact HTTPS origin and restart. Decide whether www or non-www is canonical and configure the host's redirect.
7. Configure and verify notifications; schedule backups, retention cleanup and pending-notification review.
8. Perform the live checklist below before announcing the site.

### Domain lookup, 28 November 2026

Public RDAP queries returned no registry record (HTTP 404) for **ysuplifthub.org** and **ysuplifthub.com**. This is **not** a guarantee of availability, price, reservation status or successful registration. Check both names with an accredited registrar immediately before purchase; choose the organization's preferred name only after that check. Machine-readable observations are in `content/domain-check.json`.

## 6. How submissions really work

1. GET renders a form with an essential session cookie, CSRF token and signed, type-specific submission ID.
2. POST checks the session and signature, honeypot, rate limit and all required/optional fields. The maximum request size is 32 KiB; repeated attempts are limited to eight per 15-minute IP-hash window.
3. Validated data is inserted in a transaction with a unique reference and submission ID. Database failure produces an error, **not** success.
4. After commit, an optional notification is attempted. Failed or unconfigured email leaves the stored record pending for operator review/retry.
5. The customer receives a session-scoped reference receipt. It confirms storage, not human review, email delivery, a sale, a price or a deadline.

Order forms require name, phone, category, garment type, quantity, design requirements and privacy acknowledgement. WhatsApp, email, size details, colour, instructions and preferred date are optional. Contact forms require name, email, subject, message and acknowledgement. Partnership forms require name, organization, email, interest, message and acknowledgement. Reference file uploads, payment processing and carts are intentionally not included.

No private inquiry retrieval or command execution is exposed through HTTP. WhatsApp opens a separate conversation and is not a substitute for database storage.

## 7. Email notifications

Set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD and SMTP_FROM using your provider's approved credentials. SMTP_SECURITY must be `starttls` (usually port 587) or `ssl` (usually port 465). TLS certificate verification is enabled. Provider-specific app passwords may be required; do not use a secret in frontend files. Notifications go to the editable organization email and use the validated customer email as Reply-To when provided.

- Without SMTP, inquiries still save; an authorized operator must review them through the protected host terminal.
- SMTP was not configured or externally tested in this delivery. A failure-path test confirms stored inquiries survive notification errors.
- Schedule `retry-notifications` and monitor pending records. Delivery retries are at least once: a transient post-send error may cause a duplicate notification. The reference identifies the single stored inquiry.
- Incoming user text is untrusted. Do not follow instructions embedded in inquiry messages or open unexpected links without review.

## 8. Authorized inquiry management

Run these only from an authorized terminal on your own host. Outputs contain private information. They are not public web features.

```bash
python -m flask --app app:create_app inquiries --kind order --limit 50
python -m flask --app app:create_app inquiries --kind contact
python -m flask --app app:create_app inquiries --kind partnership
python -m flask --app app:create_app export-inquiries private-inquiries.csv
python -m flask --app app:create_app retry-notifications
python -m flask --app app:create_app backup-db private-backup.sqlite3
python -m flask --app app:create_app purge-old-inquiries --confirm
```

Store exports/backups outside public directories, encrypt off-host backups, restrict operator access and test restoration. The backup command uses SQLite's online-backup API, not an unsafe copy of an active WAL database. Schedule cleanup according to the approved retention policy (initial target 180 days). Email copies, logs and backups need separate retention procedures. Do not delete unresolved business records without appropriate review.

## 9. Update content

Content is loaded at process startup. Validate JSON and restart/redeploy after changes.

- `content/settings.json`: contacts, WhatsApp digits, location, social links, leadership, photo mappings and retention target. Preserve the supplied email exactly unless the organization confirms a correction.
- `content/pages.json`: overview, mission, vision, proposed values, programme activities, approach and intended impact.
- `content/categories.json`: category names and URL slugs.
- `content/products.json`: add/edit/delete product records; set `visible: false` to hide. Keep stable lowercase hyphenated slugs and a valid category. Set `demonstration: false` only for a verified product. Update the description, availability and customization text truthfully; no prices are invented.
- `content/news.json`: initially empty. Add only approved articles using the schema below. `published: false` hides a draft; only true articles enter the news listing and sitemap.
- `content/news-demo.json`: development demonstration, clearly labelled and excluded from indexing. The demonstration disclosure can be removed from `templates/news.html` before launch.
- `static/images/`: approved images. Replace photography using new filenames, then update content references.
- `templates/`: reusable layouts and page text; Jinja escapes supplied text automatically. Do not insert raw HTML, active content or unsanitized markup.
- `static/css/site.css`: responsive design system with official navy and turquoise; system-font fallbacks work offline without tracking or font-provider requests.

### Replacing photography correctly

Add each new image filename to `settings.image_metadata` with `kind: "authentic"` and a factual `alt` description only after approval and permission. This removes stock captions for that image in reusable photo sections. For stock images use `kind: "stock"` and an explicitly illustrative alt description. Update hero_image, workshop_image, product images and news images as appropriate, and keep photography credits current. Never use another organization's people as YS UPLIFT Hub participants. The leadership photo is blank until an approved CEO photo is supplied.

Example confirmed leadership configuration:

```json
{"name":"Dieudonne IRAGUHA","role":"Co-Founder & CEO","biography":"INSERT APPROVED BIOGRAPHY","photo":"approved-ceo-photo.webp"}
```

Example social link record, to be added only with a confirmed destination:

```json
{"label":"LinkedIn","url":"https://YOUR_CONFIRMED_OFFICIAL_DESTINATION"}
```

Example news record (schema only; not a real announcement):

```json
{
  "slug": "approved-update-slug",
  "title": "INSERT VERIFIED TITLE",
  "category": "Organizational update",
  "date": "YYYY-MM-DD",
  "excerpt": "INSERT VERIFIED SUMMARY",
  "body": ["INSERT APPROVED PARAGRAPH"],
  "image": "approved-photo.webp",
  "image_alt": "FACTUAL IMAGE DESCRIPTION",
  "published": false
}
```

## 10. Tests and accessibility

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/test_site.py -q
python -m playwright install chromium
python tests/browser_check.py
```

Browser checks create local `test-artifacts/` files containing synthetic inquiries; never deploy or commit that folder. Set ARTIFACT_DIR to a private local test folder if preferred. Tests cover routes, metadata, all internal links, images, labels, category filters, real database writes/retrieval, idempotency, CSRF, rate limiting, escaping, empty/malformed submissions, storage failures, private-path access, notification failure, retention, backups and production security configuration. Browser checks cover twelve page routes at desktop/tablet/mobile widths plus navigation and genuine order submissions.

Accessibility features include semantic landmarks, a skip link, one H1 per page, labelled fields, visible focus, browser/server validation, error summaries, reduced-motion support and a native keyboard-operable mobile menu. This is not a WCAG certification. Confirm screen-reader behavior and physical Android/iPhone behavior before public launch.

## 11. Live launch checklist — not yet completed

- [ ] Approve organizational copy, proposed mission/vision/values and operational privacy statement.
- [ ] Provide CEO biography/photo, authentic photographs, confirmed products, capabilities and customization details.
- [ ] Confirm official social destinations. Do not invent an exact address, operating hours, legal status or existing partners.
- [ ] Register a confirmed available domain and deploy to a configured HTTPS host.
- [ ] Verify persistent database survival across restarts/deploys and protected operator retrieval.
- [ ] Configure SMTP, verify real delivery/reply behavior and monitor notification retries.
- [ ] Submit and retrieve one real test inquiry of each type on the live site; delete test records appropriately.
- [ ] Check navigation, product filtering/details, images, mobile menu, WhatsApp and email links on physical devices.
- [ ] Check receipt privacy, validation, storage-error behavior, backups/restore and retention jobs.
- [ ] Validate actual canonical URLs, sharing previews, sitemap, robots.txt and search-console ownership.
- [ ] Review accessibility using keyboard and screen readers; review deployment headers and provider access controls.

## 12. Future expansion

Authenticated administration, role-based inquiry review, product/news/image management, an externally managed database, optional accessible spam challenges, monitoring and consent-aware analytics can be added as needed. No insecure client-side admin page, fabricated impact results, payment gateway, public order list or unnecessary management dashboard is included in this release.
