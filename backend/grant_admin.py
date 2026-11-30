"""Trusted operator CLI: grant/revoke a role for an existing Firebase adult.

No password or identity is created. Run on the secured backend host only.
"""
import argparse
import os
from firebase_identity import FirebaseIdentity
from production import settings
from repository import Repository
from security import age


if __name__=='__main__':
    from dotenv import load_dotenv
    load_dotenv(override=False)
    settings(os.environ)
    parser=argparse.ArgumentParser()
    parser.add_argument('--uid',required=True)
    parser.add_argument('--revoke',action='store_true')
    args=parser.parse_args()
    identity=FirebaseIdentity(os.environ['FIREBASE_PROJECT_ID'])
    person=identity.auth.get_user(args.uid,app=identity.app)
    if person.disabled or not person.email_verified or (person.custom_claims or {}).get('qa_fixture'):
        raise SystemExit('Conta precisa estar verificada, ativa e fora dos lotes QA.')
    repo=Repository(os.environ['DATABASE_PATH'])
    try:
        user=repo.one('SELECT u.* FROM users u JOIN firebase_identities f ON f.user=u.id WHERE f.uid=?',(args.uid,))
        if not user or age(user['birth'])<18:raise SystemExit('Cadastre primeiro a conta adulta no aplicativo.')
        with repo.transaction():
            from service import Service
            operation='DELETE FROM administrators WHERE user=?' if args.revoke else 'INSERT OR IGNORE INTO administrators VALUES(?)'
            repo.execute(operation,(user['id'],))
            Service(repo,firebase=identity).audit('operator.admin.revoked' if args.revoke else 'operator.admin.granted',user['id'])
        print('Papel administrativo atualizado; nenhuma senha foi alterada.')
    finally:repo.db.close()
