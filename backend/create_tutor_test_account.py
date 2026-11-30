"""Create one adult Firebase QA account without granting school/admin access.

Requires CONEXIA_DEV=1, FIREBASE_PROJECT_ID=conexiabeta2, QA_PASSWORD and
GOOGLE_APPLICATION_CREDENTIALS. Credentials are written outside the repository.
Reruns preserve existing passwords and refuse identity conflicts.
"""
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

from firebase_identity import FirebaseIdentity
from repository import Repository
from service import Service

NAMESPACE = 'conexia-tutor-qa-v1'
PERSON = dict(uid=NAMESPACE, email='tutor.qa@example.com',
              name='André Henrique Ribeiro', birth='1990-04-15')


def main():
    if os.environ.get('CONEXIA_DEV') != '1' or os.environ.get('FIREBASE_PROJECT_ID') != 'conexiabeta2':
        raise SystemExit('Exclusivo do ambiente de QA conexiabeta2.')
    if os.environ.get('FIREBASE_AUTH_EMULATOR_HOST'):
        raise SystemExit('Este script exige o Firebase QA, sem Auth Emulator.')
    password = os.environ.get('QA_PASSWORD', '')
    if len(password) < 12:
        raise SystemExit('Defina QA_PASSWORD com pelo menos 12 caracteres.')
    root = Path(__file__).resolve().parent
    database = Path(os.environ.get('DATABASE_PATH', str(root / 'conexia.sqlite3')))
    if not database.is_file():
        raise SystemExit('Banco local não encontrado.')
    output = Path.home() / 'Downloads/Conexia-acessos-tutor.json'
    import firebase_admin
    from firebase_admin import auth
    app = firebase_admin.initialize_app(options={'projectId': 'conexiabeta2'}, name=NAMESPACE)
    existing = None
    for lookup, value in ((auth.get_user, PERSON['uid']), (auth.get_user_by_email, PERSON['email'])):
        try:
            user = lookup(value, app=app)
        except auth.UserNotFoundError:
            continue
        if (user.uid != PERSON['uid'] or user.email != PERSON['email']
                or (user.custom_claims or {}).get('qa_fixture') != NAMESPACE):
            raise SystemExit('Conflito de identidade; nenhuma conta será substituída.')
        existing = user
    with sqlite3.connect(database) as db:
        row = db.execute('SELECT f.uid FROM users u LEFT JOIN firebase_identities f ON f.user=u.id WHERE u.email=?', (PERSON['email'],)).fetchone()
        if row and row[0] != PERSON['uid']:
            raise SystemExit('Conflito de conta local.')
    api_key = re.search(r"apiKey: '([^']+)'", (root.parent / 'lib/firebase_options.dart').read_text(encoding='utf-8')).group(1)

    def login():
        request = urllib.request.Request(
            'https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=' + api_key,
            data=json.dumps(dict(email=PERSON['email'], password=password, returnSecureToken=True)).encode(),
            headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)['idToken']
        except urllib.error.HTTPError:
            raise RuntimeError('Login QA recusado; nenhuma senha existente foi redefinida.') from None

    if existing:
        login()
    backup = Path.home() / 'Documents/Conexia-backups' / f'tutor-{time.time_ns()}.sqlite3'
    backup.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    if not existing:
        auth.create_user(**{k: PERSON[k] for k in ('uid', 'email')}, password=password,
                         display_name=PERSON['name'], email_verified=True, app=app)
        auth.set_custom_user_claims(PERSON['uid'], {'qa_fixture': NAMESPACE}, app=app)
    bearer = login()
    repo = Repository(str(database))
    try:
        api = Service(repo, development=True, firebase=FirebaseIdentity('conexiabeta2'))
        api.dispatch('POST', '/auth/firebase', {'name': PERSON['name'], 'birth': PERSON['birth']}, bearer)
        if not existing:
            api.dispatch('PATCH', '/me', {'bio': 'Tutor de teste: tecnologia, leitura e aprendizagem criativa.', 'private': True}, bearer)
        account = api.dispatch('GET', '/me', {}, bearer)
        students = api.dispatch('GET', '/school/students', {}, bearer)['items']
        invitations = api.dispatch('GET', '/school/invitations', {}, bearer)['items']
        assert not repo.one('SELECT user FROM administrators WHERE user=?', (account['id'],))
        assert not repo.rows('PRAGMA foreign_key_check')
        output.write_text(json.dumps(dict(
            project='conexiabeta2', namespace=NAMESPACE,
            notice='Pessoa fictícia de QA; confirmação de e-mail simulada. Acesso escolar exige convite, aceite e autorização familiar.',
            tutor=dict(PERSON, password=password, local_id=account['id']),
            validated=dict(firebaseLogin=True, administrator=False,
                           accessibleStudents=len(students), pendingInvitations=len(invitations))),
            ensure_ascii=False, indent=2), encoding='utf-8')
        print('Conta de tutor QA preparada; login Firebase e isolamento escolar validados.')
        print('Alunos acessíveis:', len(students), '| Convites pendentes:', len(invitations))
        print('Acessos salvos fora do Git:', output)
    finally:
        repo.db.close()


if __name__ == '__main__':
    main()
