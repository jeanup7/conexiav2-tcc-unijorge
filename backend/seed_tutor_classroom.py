"""Four additional fictional pupils and reproducible, labeled school activity.

Development-only QA fixture. No photos, biometric checks or real-user activity.
Passwords and manifests are exported outside Git. Existing permissions survive.
"""
import json
import os
import random
import re
import sqlite3
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from enrollment_review import VERSION, current, event
from firebase_identity import FirebaseIdentity
from repository import Repository
from security import token
from service import Service

BATCH = 'conexia-classroom-qa-v1'
SPECS = [
    ('alice', 'Alice Beatriz Almeida', 'AliceInventa', '2015-03-12', 1, 'Arte, leitura e pequenas invenções.'),
    ('miguel', 'Miguel Costa Ribeiro', 'MiguelCiencia', '2012-09-08', 3, 'Ciência, robótica e jogos cooperativos.'),
    ('helena', 'Helena Souza Carvalho', 'HelenaEmNotas', '2014-06-20', 6, 'Música, desenho e descobertas na natureza.'),
    ('davi', 'Davi Matheus Barbosa', 'DaviEmMovimento', '2011-11-02', 14, 'Esportes, quadrinhos e projetos de tecnologia.'),
]
CATEGORIES = ['art', 'education', 'music', 'sports', 'anime', 'games']


def main():
    if (os.environ.get('CONEXIA_DEV') != '1' or os.environ.get('FIREBASE_PROJECT_ID') != 'conexiabeta2'
            or os.environ.get('FIREBASE_AUTH_EMULATOR_HOST')):
        raise SystemExit('Use exclusivamente o Firebase QA conexiabeta2.')
    password = os.environ.get('QA_PASSWORD', '')
    if len(password) < 12:
        raise SystemExit('Defina QA_PASSWORD com pelo menos 12 caracteres.')
    root = Path(__file__).resolve().parent
    database = Path(os.environ.get('DATABASE_PATH', str(root / 'conexia.sqlite3')))
    if not database.is_file():
        raise SystemExit('Banco local não encontrado.')
    downloads = Path.home() / 'Downloads'
    output = downloads / 'Conexia-acessos-turma-teste.json'
    with sqlite3.connect(database) as check:
        if check.execute('SELECT 1 FROM seed_runs WHERE namespace=?', (BATCH,)).fetchone():
            print('Turma e registros já preparados; nenhuma duplicação ou permissão alterada.')
            return
    adults = json.loads((downloads / 'Conexia-15-acessos-teste.json').read_text(encoding='utf-8'))
    tf = json.loads((downloads / 'Conexia-acessos-tutor.json').read_text(encoding='utf-8'))
    if adults['namespace'] != 'conexia-manual15-v1' or tf['namespace'] != 'conexia-tutor-qa-v1':
        raise SystemExit('Arquivos de QA incorretos.')
    tutor = tf['tutor']
    if tutor['uid'] != 'conexia-tutor-qa-v1':
        raise SystemExit('Tutor fora do lote reservado.')
    guardians = {p['uid']: p for p in adults['accounts']}
    families = [dict(guardian=guardians[f'conexia-manual15-v1-{g:02}'],
                    child=dict(uid=BATCH+'-'+slug, email=slug+'.turma.qa@example.com', name=name,
                               nickname=nick, birth=birth, bio=bio, password=password))
                for slug, name, nick, birth, g, bio in SPECS]
    identity = FirebaseIdentity('conexiabeta2')
    auth, app = identity.auth, identity.app
    key = re.search(r"apiKey: '([^']+)'", (root.parent / 'lib/firebase_options.dart').read_text(encoding='utf-8')).group(1)

    def login(person, namespace):
        user = auth.get_user(person['uid'], app=app)
        if user.email != person['email'] or (user.custom_claims or {}).get('qa_fixture') != namespace:
            raise RuntimeError('Conflito de identidade QA.')
        request = urllib.request.Request('https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key='+key,
            data=json.dumps(dict(email=person['email'], password=person['password'], returnSecureToken=True)).encode(),
            headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)['idToken']

    tt = login(tutor, 'conexia-tutor-qa-v1')
    parents = {f['guardian']['uid']: login(f['guardian'], 'conexia-manual15-v1') for f in families}
    # Refuse foreign identities and validate passwords before modifying any account.
    for f in families:
        c = f['child']
        for lookup, value in ((auth.get_user, c['uid']), (auth.get_user_by_email, c['email'])):
            try:
                user = lookup(value, app=app)
            except auth.UserNotFoundError:
                continue
            if user.uid != c['uid'] or user.email != c['email'] or (user.custom_claims or {}).get('qa_fixture') != BATCH:
                raise RuntimeError('Conta existente não pertence a este lote.')
            login(c, BATCH)
    backup = Path.home() / 'Documents/Conexia-backups' / f'classroom-{time.time_ns()}.sqlite3'
    backup.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as source, sqlite3.connect(backup) as target:
        source.backup(target)
        for f in families:
            c = f['child']
            row = source.execute('SELECT f.uid FROM users u LEFT JOIN firebase_identities f ON f.user=u.id WHERE u.email=?', (c['email'],)).fetchone()
            if row and row[0] != c['uid']:
                raise RuntimeError('Conflito de cadastro local.')
    notice = 'QA SINTÉTICO: famílias, consentimentos, aprovação cadastral sem foto e atividade de demonstração; não são registros de pessoas reais.'
    # Save credentials before provisioning so partial remote runs are recoverable.
    output.write_text(json.dumps(dict(namespace=BATCH, project='conexiabeta2', notice=notice, families=families), ensure_ascii=False, indent=2), encoding='utf-8')
    child_tokens = {}
    for f in families:
        c = f['child']
        try:
            auth.get_user(c['uid'], app=app)
        except auth.UserNotFoundError:
            auth.create_user(uid=c['uid'], email=c['email'], password=password,
                             display_name=c['nickname'], email_verified=True, app=app)
            auth.set_custom_user_claims(c['uid'], {'qa_fixture': BATCH}, app=app)
        child_tokens[c['uid']] = login(c, BATCH)
    repo = Repository(str(database))
    try:
        api = Service(repo, development=True, firebase=identity, review_required=True)
        tid = api.dispatch('GET', '/me', {}, tt)['id']
        now = time.time()
        with repo.transaction():
            for f in families:
                c, g = f['child'], f['guardian']
                gt, ct = parents[g['uid']], child_tokens[c['uid']]
                result = api.dispatch('POST', '/guardian/children',
                    dict(childToken=ct, name=c['name'], birth=c['birth'], consent=True), gt)
                cid = c['local_id'] = result['user']['id']
                api.dispatch('PATCH', '/me', dict(name=c['nickname'], bio=c['bio'], private=True), ct)
                guardian_id = api.dispatch('GET', '/me', {}, gt)['id']
                if current(api, cid) is not None or repo.one('SELECT child FROM review_consents WHERE child=?', (cid,)):
                    raise RuntimeError('Revisão existente: este seed não altera decisões anteriores.')
                api.dispatch('POST', f'/enrollment/children/{cid}/consent', dict(granted=True, consentVersion=VERSION), gt)
                rid = token()
                repo.execute('INSERT INTO enrollment_reviews VALUES(?,?,?,?,?,?,?,?,?)',
                    (rid, cid, guardian_id, VERSION, 'approved', notice, now, now, None))
                event(api, rid, None, 'qa.fixture.approved', notice)
                if repo.one('SELECT id FROM tutor_links WHERE child=?', (cid,)) or repo.one('SELECT child FROM school_privacy WHERE child=?', (cid,)):
                    raise RuntimeError('Permissão escolar existente; não será substituída.')
                if not api.contact(guardian_id, tid):
                    request = api.dispatch('POST', '/contacts', {'target': tid}, gt)
                    if request['status'] != 'approved':
                        api.dispatch('POST', '/contacts/approve', {'target': guardian_id}, tt)
                invite = api.dispatch('POST', f'/school/children/{cid}/tutors',
                    dict(tutorId=tid, scope='history', consent=True, consentVersion='school-v1'), gt)
                api.dispatch('POST', f'/school/invitations/{invite["id"]}/decision', dict(accept=True), tt)
                api.dispatch('PATCH', f'/school/children/{cid}/privacy', dict(mode='shared'), gt)
                # Only newly created synthetic delegations receive synthetic past dates.
                # This lets historical fixtures obey the real "after consent" filter.
                start = now - 8*86400
                repo.execute('UPDATE tutor_links SET created=?,updated=?,expires=? WHERE id=?', (start, start, start+7*86400, invite['id']))
                repo.execute('UPDATE school_privacy SET updated=? WHERE child=?', (start, cid))
                repo.execute('INSERT INTO school_audit VALUES(?,?,?,?,?)', (token(), cid, None, 'qa.synthetic.timeline', now))
            # Keep existing three pupils at summary scope; add records after their
            # actual consent. New pupils have explicit synthetic week-long history.
            students = api.dispatch('GET', '/school/students', {}, tt)['items']
            reserved = {'conexia-families-qa-v1-sofia', 'conexia-families-qa-v1-leo', 'conexia-families-qa-v1-bia'} | {f['child']['uid'] for f in families}
            rng = random.Random(20261125)
            counts = {}
            for index, student in enumerate(students):
                cid = student['id']
                identity_row = repo.one('SELECT uid FROM firebase_identities WHERE user=?', (cid,))
                if not identity_row or identity_row['uid'] not in reserved:
                    continue
                link = repo.one("SELECT updated FROM tutor_links WHERE child=? AND tutor=? AND state='active'", (cid, tid))
                pref = repo.one('SELECT updated FROM school_privacy WHERE child=?', (cid,))
                since = max(now-7*86400, link['updated'], pref['updated'])
                n = 18 + index*5
                for j in range(n):
                    seen = since + (now-since)*(j+1)/(n+1)
                    category = CATEGORIES[(index+rng.randrange(4)) % len(CATEGORIES)]
                    day = datetime.fromtimestamp(seen, timezone.utc).strftime('%Y-%m-%d')
                    key = f'{BATCH}-activity-{identity_row["uid"]}-{j}'
                    repo.execute('INSERT INTO feed_views VALUES(?,?,?,?,?,?,?,?)',
                        (key, cid, None, key, category, day, seen, seen+0.1))
                # Each inserted row is traceable by namespace and no real post is
                # implied. Audited as simulated exposure, not homework completion.
                repo.execute('INSERT INTO school_audit VALUES(?,?,?,?,?)', (token(), cid, None, 'qa.simulated.activity', now))
                activity = api.dispatch('GET', f'/school/children/{cid}/activity', {}, tt)
                assert activity['total'] >= n
                counts[student['name']] = n
            assert len(counts) == 7
            assert not repo.rows('PRAGMA foreign_key_check')
            manifest = dict(notice=notice, students=students, simulatedRecords=counts)
            repo.execute('INSERT INTO seed_runs VALUES(?,?,?)', (BATCH, now, json.dumps(manifest)))
        output.write_text(json.dumps(dict(namespace=BATCH, project='conexiabeta2', notice=notice, families=families, result=manifest), ensure_ascii=False, indent=2), encoding='utf-8')
        print('Turma validada:', len(counts), 'alunos;', sum(counts.values()), 'registros simulados.')
        for name, count in counts.items():
            print(name, ':', count)
        print('Acessos e resultado fora do Git:', output)
    finally:
        repo.db.close()


if __name__ == '__main__':
    main()
