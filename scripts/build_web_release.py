"""Validate public build configuration before generating a release artifact."""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit


def validate(config):
    required=('API_URL','FIREBASE_PROJECT_ID','FIREBASE_API_KEY','FIREBASE_APP_ID','FIREBASE_MESSAGING_SENDER_ID','FIREBASE_AUTH_DOMAIN')
    if any(not isinstance(config.get(k),str) or not config[k].strip() or 'replace-' in config[k] or 'your-' in config[k] for k in required):
        raise ValueError('Preencha as opções públicas de API e Firebase; não use os placeholders do exemplo.')
    uri=urlsplit(config['API_URL'])
    if uri.scheme!='https' or not uri.hostname or uri.hostname in ('localhost','127.0.0.1','::1') or uri.username or uri.password or uri.query or uri.fragment:
        raise ValueError('API_URL exige HTTPS e não pode apontar para um servidor local.')
    allowed=set(required)|{'FIREBASE_STORAGE_BUCKET','FIREBASE_IOS_BUNDLE_ID','DEMO_ACCESS'}
    if set(config)-allowed:raise ValueError('O build aceita somente a lista explícita de configurações públicas; remova campos extras e segredos.')


if __name__=='__main__':
    root=Path(__file__).resolve().parent.parent
    path=Path(sys.argv[1] if len(sys.argv)>1 else root/'config/frontend.json').resolve()
    validate(json.loads(path.read_text(encoding='utf-8')))
    flutter=shutil.which('flutter')
    if not flutter:raise SystemExit('Flutter não encontrado no PATH.')
    subprocess.run([flutter,'build','web','--release','--no-wasm-dry-run','--dart-define-from-file='+str(path)],cwd=root,check=True)
