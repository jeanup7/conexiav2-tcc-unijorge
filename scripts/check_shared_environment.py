"""Fail before release when Android and Web target different data environments."""
import json
from pathlib import Path
from urllib.parse import urlsplit


def validate(web,android):
    for key in ('API_URL','FIREBASE_PROJECT_ID','FIREBASE_AUTH_DOMAIN'):
        left,right=(config.get(key,'').strip().rstrip('/') for config in (web,android))
        if not left or left!=right:raise ValueError('Web/Android precisam compartilhar '+key)
    uri=urlsplit(web['API_URL'])
    if uri.scheme!='https' or not uri.hostname or uri.query or uri.fragment or uri.username:
        raise ValueError('A API compartilhada precisa usar HTTPS sem credenciais na URL.')
    # Firebase APP_ID differs by platform and must not be forced to match.


if __name__=='__main__':
    root=Path(__file__).resolve().parent.parent
    validate(*(json.loads((root/'config'/name).read_text(encoding='utf-8')) for name in ('frontend.json','android.json')))
    print('Web e Android compartilham a mesma API e o mesmo projeto de autenticação.')
