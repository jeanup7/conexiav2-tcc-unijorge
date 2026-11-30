"""Link only the three reserved QA families to the reserved QA tutor.

Uses real Firebase logins and school service routes. Enrollment approval is a
clearly audited synthetic fixture, never a claim of human/photo verification.
Does not alter Lucas, passwords, existing reviews or revoked school permissions.
"""
import json
import os
import re
import sqlite3
import time
import urllib.request
from pathlib import Path

from enrollment_review import VERSION, current, event
from firebase_identity import FirebaseIdentity
from repository import Repository
from security import token
from service import Service

NAMESPACE = 'conexia-tutor-students-qa-v1'
CHILDREN = {'conexia-families-qa-v1-sofia', 'conexia-families-qa-v1-leo', 'conexia-families-qa-v1-bia'}


def main():
    if os.environ.get('CONEXIA_DEV') != '1' or os.environ.get('FIREBASE_PROJECT_ID') != 'conexiabeta2' or os.environ.get('FIREBASE_AUTH_EMULATOR_HOST'):
        raise SystemExit('Exclusivo do Firebase QA conexiabeta2.')
    root = Path(__file__).resolve().parent
    database = Path(os.environ.get('DATABASE_PATH', str(root / 'conexia.sqlite3')))
    if not database.is_file():
        raise SystemExit('Banco local não encontrado.')
    downloads = Path.home() / 'Downloads'
    families = json.loads((downloads / 'Conexia-acessos-familias-teste.json').read_text(encoding='utf-8'))
    fixture = json.loads((downloads / 'Conexia-acessos-tutor.json').read_text(encoding='utf-8'))
    if families['namespace'] != 'conexia-families-qa-v1' or fixture['namespace'] != 'conexia-tutor-qa-v1':
        raise SystemExit('Lotes de QA incorretos.')
    if {f['child']['uid'] for f in families['families']} != CHILDREN:
        raise SystemExit('Este seed aceita somente as três famílias reservadas.')
    tutor = fixture['tutor']
    if tutor['uid'] != 'conexia-tutor-qa-v1':
        raise SystemExit('Tutor fora do lote reservado.')
    identity = FirebaseIdentity('conexiabeta2')
    key = re.search(r"apiKey: '([^']+)'", (root.parent / 'lib/firebase_options.dart').read_text(encoding='utf-8')).group(1)

    def login(person):
        user = identity.auth.get_user(person['uid'], app=identity.app)
        expected = ('conexia-tutor-qa-v1' if person['uid'] == tutor['uid'] else
                    'conexia-families-qa-v1' if person['uid'] in CHILDREN else 'conexia-manual15-v1')
        if user.email != person['email'] or (user.custom_claims or {}).get('qa_fixture') != expected:
            raise RuntimeError('Identidade não pertence aos lotes de QA esperados.')
        request = urllib.request.Request('https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=' + key,
            data=json.dumps(dict(email=person['email'], password=person['password'], returnSecureToken=True)).encode(),
            headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)['idToken']

    # Authenticate every participant before changing local data.
    tt = login(tutor)
    tokens = [(f, login(f['guardian']), login(f['child'])) for f in families['families']]
    backup = Path.home() / 'Documents/Conexia-backups' / f'tutor-students-{time.time_ns()}.sqlite3'
    backup.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    repo = Repository(str(database))
    try:
        api = Service(repo, development=True, firebase=identity, review_required=True)
        tutor_id = api.dispatch('GET', '/me', {}, tt)['id']
        with repo.transaction():
            for f, gt, ct in tokens:
                guardian = api.dispatch('GET', '/me', {}, gt)
                child = api.dispatch('GET', '/me', {}, ct)
                cid = child['id']
                link = repo.one('SELECT * FROM guardian_links WHERE child=?', (cid,))
                if not link or link['guardian'] != guardian['id'] or link['state'] != 'active':
                    raise RuntimeError('Vínculo familiar indisponível; nenhuma permissão será restaurada.')
                # Do not overwrite any real/manual review or earlier revocation.
                case = current(api, cid)
                if case is None:
                    if repo.one('SELECT child FROM review_consents WHERE child=?', (cid,)):
                        raise RuntimeError('Autorização de revisão já existente; revise manualmente.')
                    api.dispatch('POST', f'/enrollment/children/{cid}/consent',
                                 {'granted': True, 'consentVersion': VERSION}, gt)
                    rid, now = token(), time.time()
                    reason = 'QA SINTÉTICO: liberação do lote escolar fictício; sem foto e sem revisão humana.'
                    repo.execute('INSERT INTO enrollment_reviews VALUES(?,?,?,?,?,?,?,?,?)',
                                 (rid, cid, guardian['id'], VERSION, 'approved', reason, now, now, None))
                    event(api, rid, None, 'qa.fixture.approved', reason)
                api.active(repo.one('SELECT * FROM users WHERE id=?', (cid,)))
                # Existing revoked/paused permissions are never silently restored.
                previous = repo.rows('SELECT state FROM tutor_links WHERE child=? AND tutor=?', (cid, tutor_id))
                privacy = repo.one('SELECT mode FROM school_privacy WHERE child=?', (cid,))
                if any(p['state'] not in ('pending', 'active') for p in previous) or (privacy and privacy['mode'] != 'shared'):
                    raise RuntimeError('Permissão escolar anterior encerrada/pausada; revise manualmente.')
                if not api.contact(guardian['id'], tutor_id):
                    request = api.dispatch('POST', '/contacts', {'target': tutor_id}, gt)
                    if request['status'] != 'approved':
                        api.dispatch('POST', '/contacts/approve', {'target': guardian['id']}, tt)
                invite = api.dispatch('POST', f'/school/children/{cid}/tutors',
                    {'tutorId': tutor_id, 'scope': 'summary', 'consent': True, 'consentVersion': 'school-v1'}, gt)
                api.dispatch('POST', f'/school/invitations/{invite["id"]}/decision', {'accept': True}, tt)
                api.dispatch('PATCH', f'/school/children/{cid}/privacy', {'mode': 'shared'}, gt)
                api.dispatch('GET', f'/school/children/{cid}/activity', {}, tt)
            students = api.dispatch('GET', '/school/students', {}, tt)['items']
            assert {f['child']['local_id'] for f in families['families']} <= {s['id'] for s in students}
            assert not repo.rows('PRAGMA foreign_key_check')
        result = dict(namespace=NAMESPACE, notice='Convites, aceites e consentimentos simulados para famílias fictícias de QA. Aprovação cadastral sintética, sem foto ou revisão humana.', students=students)
        (downloads / 'Conexia-tutor-alunos-teste.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print('Vínculos escolares validados:', ', '.join(s['name'] for s in students))
    finally:
        repo.db.close()


if __name__ == '__main__':
    main()
