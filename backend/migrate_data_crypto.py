"""Offline, explicit migration/rotation; dry-run by default. Never prints keys/data."""
import argparse
import json
import os
import sqlite3
from pathlib import Path
from urllib.parse import quote
from backup import backup
from data_crypto import DataCrypto, PREFIX, CryptoError

def records(db):
    for row in db.execute('SELECT id,birth FROM users'):
        yield 'users','id',row[0],'birth','pii',['users',row[0],'birth'],row[1]
    for row in db.execute('SELECT child,child_name FROM guardian_links'):
        yield 'guardian_links','child',row[0],'child_name','pii',['guardian_links',row[0],'child_name'],row[1]
    for row in db.execute('SELECT id,sender,recipient,created,text FROM messages'):
        yield 'messages','id',row[0],'text','messages',['messages',row[0],row[1],row[2],float(row[3])],row[4]
    for row in db.execute("SELECT report,evidence FROM report_context WHERE target_type='message' AND evidence IS NOT NULL"):
        yield 'report_context','report',row[0],'evidence','messages',['report_context',row[0]],row[1]

def inspect(source,crypto):
    db=sqlite3.connect('file:'+quote(Path(source).resolve().as_posix(),safe='/:')+'?mode=ro',uri=True)
    try:
        counts={'plaintext':0,'encrypted':0}
        for *_,purpose,context,value in records(db):
            if value.startswith(PREFIX):
                crypto.decrypt(purpose,context,value);counts['encrypted']+=1
            else:counts['plaintext']+=1
        return counts
    finally:db.close()

def migrate(source,backup_path,crypto):
    if os.environ.get('CONEXIA_MAINTENANCE')!='1':raise ValueError('Stop the API and set CONEXIA_MAINTENANCE=1 before migration')
    source,backup_path=Path(source).resolve(),Path(backup_path).resolve()
    root=Path(__file__).resolve().parent.parent
    if backup_path.is_relative_to(root):raise ValueError('Backup must remain outside the Git repository')
    inspect(source,crypto) # validate every historical key/tag before mutating anything
    backup(source,backup_path)
    from repository import Repository
    repo=Repository(str(source),cryptor=crypto,migration=True)
    try:
        with repo.transaction():
            for table,pk,uid,column,purpose,context,value in list(records(repo.db)):
                plain=crypto.decrypt(purpose,context,value) if value.startswith(PREFIX) else value
                if value.startswith(PREFIX) and json.loads(value[5:])['key_version']==crypto.active[purpose]:continue
                encrypted=crypto.encrypt(repo.db,purpose,context,plain)
                repo.db.execute(f'UPDATE {table} SET {column}=? WHERE {pk}=?',(encrypted,uid))
        # Remove old free pages and committed plaintext WAL from this working copy.
        repo.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        repo.db.execute('VACUUM')
        repo.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        if repo.db.execute('PRAGMA quick_check').fetchone()[0]!='ok' or repo.db.execute('PRAGMA foreign_key_check').fetchall():raise CryptoError()
        result=inspect(source,crypto)
        if result['plaintext']:raise CryptoError()
        return result
    finally:repo.db.close()

if __name__=='__main__':
    from dotenv import load_dotenv
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True)
    parser.add_argument('--backup')
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--env-file',help='Private dotenv outside the repository')
    args=parser.parse_args()
    load_dotenv(args.env_file,override=False)
    try:
        crypto=DataCrypto.environment()
        if not crypto:raise CryptoError()
        if args.apply:
            if not args.backup:raise ValueError('Specify a new protected backup path')
            result=migrate(args.database,args.backup,crypto)
        else:result=inspect(args.database,crypto)
        print(json.dumps(result))
    except Exception:
        raise SystemExit('Operation aborted. Check key versions, integrity, maintenance and backup path; no secret is logged.') from None
