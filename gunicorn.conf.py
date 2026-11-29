"""Production startup behind a host-managed HTTPS reverse proxy."""
import os
bind = '127.0.0.1:' + os.getenv('PORT', '8000')
# Initialize the database once in the master before workers are forked.
preload_app = True
workers = 2
threads = 2
timeout = 30
accesslog = '-'
errorlog = '-'
capture_output = True
# Proxy trust is managed by app.py via TRUST_PROXY. Do not enable direct access.
forwarded_allow_ips = '127.0.0.1'
