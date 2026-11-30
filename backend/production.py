"""Single-instance production entry point behind a TLS reverse proxy.

Use a persistent local volume, never a serverless/ephemeral SQLite filesystem.
The shared HTTP handler keeps the exact API parsing/authorization semantics.
"""
import io
import ipaddress
import logging
import os
import sqlite3
import time
from email.message import Message
from http import HTTPStatus
from pathlib import Path
from threading import Event, Thread, RLock
from types import SimpleNamespace
from urllib.parse import urlsplit

from enrollment_review import ReviewVault
from firebase_identity import FirebaseIdentity
from repository import Repository
from security import ApiError, digest
from server import Handler
from service import Service


def settings(env):
    if env.get('CONEXIA_ENV') not in ('production','demo') or env.get('CONEXIA_DEV', '0') != '0':
        raise ValueError('Production requires CONEXIA_ENV=production and CONEXIA_DEV=0')
    for key in ('FIREBASE_AUTH_EMULATOR_HOST', 'CONEXIA_LEGACY_AUTH', 'CONEXIA_INTEGRATION_TEST', 'CONEXIA_VISION_MODELS'):
        if env.get(key):
            raise ValueError('Development features must be absent: '+key)
    mode=env.get('CONEXIA_MEDIA_STORAGE','firebase')
    if mode not in ('firebase','sqlite'):raise ValueError('CONEXIA_MEDIA_STORAGE must be firebase or sqlite')
    required=('FIREBASE_PROJECT_ID', 'DATABASE_PATH', 'ALLOWED_ORIGINS')
    if not env.get('CONEXIA_REVIEW_KEY'):required+=('CONEXIA_REVIEW_KEY_FILE',)
    if mode=='firebase':required+=('CONEXIA_MEDIA_BUCKET',)
    for key in required:
        if not env.get(key):
            raise ValueError('Missing production configuration: '+key)
    if env.get('CONEXIA_REVIEW_REQUIRED', '1') != '1':
        raise ValueError('Enrollment review is mandatory in production')
    for key in ('DATABASE_PATH', 'CONEXIA_REVIEW_KEY_FILE'):
        if env.get(key) and not Path(env[key]).is_absolute():
            raise ValueError(key+' requires an absolute persistent path')
    origins=set(v.strip() for v in env['ALLOWED_ORIGINS'].split(',') if v.strip())
    for origin in origins:
        uri=urlsplit(origin)
        if (uri.scheme != 'https' or not uri.hostname or uri.hostname in ('localhost','127.0.0.1','::1')
                or uri.username or uri.password or uri.path or uri.query or uri.fragment or '*' in origin):
            raise ValueError('Origins must be explicit HTTPS origins without paths')
    if not origins:raise ValueError('At least one HTTPS origin is required')
    if env.get('TRUSTED_PROXY'):ipaddress.ip_address(env['TRUSTED_PROXY'])
    return origins


class PersistentService(Service):
    """Limits survive restarts and remain atomic with the service transaction."""
    def __init__(self, *args, rate_limit_path=':memory:', **kwargs):
        super().__init__(*args, **kwargs)
        self._limit_lock=RLock()
        self._limit_db=sqlite3.connect(rate_limit_path,check_same_thread=False,timeout=5)
        self._limit_db.execute('CREATE TABLE IF NOT EXISTS request_limits(key TEXT PRIMARY KEY, expires REAL NOT NULL, count INTEGER NOT NULL)')
        self._limit_db.commit()

    def limit(self, key, ceiling=60, window=60):
        now=time.time();hashed=digest(repr(key))
        # Separate database commits even when the business request is rejected.
        with self._limit_lock, self._limit_db:
            self._limit_db.execute('DELETE FROM request_limits WHERE expires<=?', (now,))
            value=self._limit_db.execute('SELECT count FROM request_limits WHERE key=?', (hashed,)).fetchone()
            if value and value[0]>=ceiling:raise ApiError(429,'Muitas tentativas. Aguarde antes de tentar novamente.')
            self._limit_db.execute('INSERT INTO request_limits VALUES(?,?,1) ON CONFLICT(key) DO UPDATE SET count=count+1', (hashed,now+window))


class Application:
    def __init__(self, service, origins):
        self.service=service;self.origins=origins

    def __call__(self, env, start_response):
        handler=Handler.__new__(Handler)
        handler.command=env['REQUEST_METHOD']
        handler.path=env.get('PATH_INFO','/')+('?' + env['QUERY_STRING'] if env.get('QUERY_STRING') else '')
        headers=Message()
        for key,value in env.items():
            if key.startswith('HTTP_'):headers[key[5:].replace('_','-')]=value
        for key in ('CONTENT_TYPE','CONTENT_LENGTH'):
            if env.get(key):headers[key.replace('_','-')]=env[key]
        handler.headers=headers;handler.server=self
        handler.client_address=(env.get('REMOTE_ADDR','unknown'),0)
        handler.connection=SimpleNamespace(settimeout=lambda _:None)
        handler.rfile=env['wsgi.input'];handler.wfile=io.BytesIO()
        handler.request_version='HTTP/1.1'
        handler.log_request=lambda *args:None
        captured=[]
        handler.send_response=lambda status:captured.append(status)
        response_headers=[]
        handler.send_header=lambda key,value:response_headers.append((key,value))
        handler.end_headers=lambda:None
        try:
            self.service.limit(('http',handler.client_address[0]),120,60)
            if handler.command == 'OPTIONS':handler.do_OPTIONS()
            elif handler.command in ('GET','POST','PATCH','DELETE'):handler.handle_api()
            else:handler.respond(405,{'error':{'message':'Método não permitido'}})
        except ApiError as error:
            handler.respond(error.status,{'error':{'message':error.message}})
        except sqlite3.OperationalError:
            handler.respond(503,{'error':{'message':'Serviço temporariamente ocupado.'}})
        status=captured[0]
        start_response(str(status)+' '+HTTPStatus(status).phrase,response_headers)
        return [handler.wfile.getvalue()]


def create_application():
    origins=settings(os.environ)
    identity=FirebaseIdentity(os.environ['FIREBASE_PROJECT_ID'])
    storage=None
    if os.environ.get('CONEXIA_MEDIA_STORAGE','firebase')=='firebase':
        from media_storage import FirebaseMediaStorage
        storage=FirebaseMediaStorage(identity.app,os.environ['CONEXIA_MEDIA_BUCKET'])
    # Key must already exist in a secret mount. Never generate an ephemeral key.
    secret=os.environ.get('CONEXIA_REVIEW_KEY')
    vault=ReviewVault(secret.encode() if secret else Path(os.environ['CONEXIA_REVIEW_KEY_FILE']).read_bytes().strip())
    db=Path(os.environ['DATABASE_PATH'])
    db.parent.mkdir(parents=True,exist_ok=True)
    repo=Repository(str(db))
    try:
        for photo in repo.rows('SELECT cipher FROM review_photos'):
            try:vault.decrypt(photo['cipher'])
            except Exception:raise ValueError('A chave configurada não abre as capturas existentes; restaure a chave original.') from None
        if storage is None and (
                repo.one('SELECT 1 FROM media_objects LIMIT 1') or
                repo.one('SELECT 1 FROM media_transfers LIMIT 1') or
                repo.one('SELECT 1 FROM media_uploads LIMIT 1') or
                repo.one('SELECT 1 FROM media_deletions LIMIT 1')):
            raise ValueError('SQLite media mode requires a database without cloud objects or pending cloud jobs; reconcile the migration before switching storage.')
        if os.environ['CONEXIA_ENV']=='production' and (repo.one("SELECT 1 FROM firebase_identities WHERE uid LIKE 'conexia-%qa%' OR uid LIKE 'conexia-manual15-%' OR uid LIKE 'conexia-e2e-demo-v1-%'") or repo.one('SELECT 1 FROM seed_runs LIMIT 1')):
            raise ValueError('Use a separate production database without QA accounts or seeds')
        service=PersistentService(repo, rate_limit_path=str(db)+'.limits.sqlite3', firebase=identity, administration=True, media_storage=storage,
                                  review_required=True,review_vault=vault)
        service.allow_demo=os.environ['CONEXIA_ENV']=='demo'
        return Application(service,origins)
    except BaseException:
        repo.db.close();raise


def main():
    from dotenv import load_dotenv
    load_dotenv(override=False)
    if os.environ.get('CONEXIA_MAINTENANCE')=='1':
        settings(os.environ)
        from waitress import serve
        def maintenance_app(env,start):
            healthy=env.get('PATH_INFO')=='/health'
            body=b'{"status":"maintenance"}'
            start('200 OK' if healthy else '503 Service Unavailable',[('Content-Type','application/json'),('Cache-Control','no-store'),('Content-Length',str(len(body)))])
            return [body]
        serve(maintenance_app,host=os.environ.get('HOST','0.0.0.0'),port=int(os.environ.get('PORT','8080')),threads=2,max_request_body_size=1024,expose_tracebacks=False)
        return
    app=create_application()
    stop=Event()
    def maintenance():
        next_purge=0
        while not stop.is_set():
            try:
                if time.monotonic()>=next_purge:
                    app.service.maintain();next_purge=time.monotonic()+3600
                app.service.process_identity_deletions()
                app.service.process_media_jobs()
            except Exception:
                logging.error('maintenance_failed')
            stop.wait(30)
    worker=Thread(target=maintenance,daemon=True);worker.start()
    try:
        from waitress import serve
        proxy={}
        if os.environ.get('TRUSTED_PROXY'):
            proxy=dict(trusted_proxy=os.environ['TRUSTED_PROXY'],trusted_proxy_headers={'x-forwarded-for','x-forwarded-proto'})
        serve(app,host=os.environ.get('HOST','0.0.0.0'),port=int(os.environ.get('PORT','8080')),
              threads=4,max_request_body_size=7100000,max_request_header_size=16384,
              channel_timeout=30,expose_tracebacks=False,clear_untrusted_proxy_headers=True,**proxy)
    finally:
        stop.set();worker.join(timeout=35)
        if not worker.is_alive():
            app.service.repo.db.close();app.service._limit_db.close()


if __name__=='__main__':main()
