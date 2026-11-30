"""Export only reserved demo identities; import once while HTTP is in maintenance."""
import argparse
import hashlib
import os
import sqlite3
import time
from pathlib import Path
from urllib.parse import quote
from backup import backup
from demo_accounts import demo_identity
from enrollment_review import ReviewVault

VOLUME=Path('/data')


def connect(path):
    return sqlite3.connect('file:'+quote(Path(path).resolve().as_posix(),safe='/:')+'?mode=ro',uri=True)


def validate(path,key):
    db=connect(path)
    try:
        if db.execute('PRAGMA quick_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('Invalid database integrity')
        identities=db.execute('SELECT uid FROM firebase_identities').fetchall()
        if len(identities)!=23 or not all(demo_identity(row[0]) for row in identities):raise ValueError('Import requires exactly the 23 reserved demo identities')
        if db.execute('SELECT count(*) FROM users').fetchone()[0]!=23:raise ValueError('Unexpected extra identities')
        vault=ReviewVault(key)
        for row in db.execute('SELECT cipher FROM review_photos'):vault.decrypt(row[0])
        for table in ('media_objects','media_transfers','media_uploads','media_deletions','identity_deletions','sessions','challenges'):
            if db.execute('SELECT 1 FROM '+table+' LIMIT 1').fetchone():raise ValueError('Unexpected pending operation or session: '+table)
    finally:db.close()


def export_demo(source,destination,key):
    source,destination=Path(source).resolve(),Path(destination).resolve()
    root=Path(__file__).resolve().parent.parent
    if destination.is_relative_to(root):raise ValueError('Export must remain outside the repository')
    backup(source,destination)
    db=sqlite3.connect(destination)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        keep=[r[0] for r in db.execute('SELECT user,uid FROM firebase_identities') if demo_identity(r[1])]
        if len(keep)!=23:raise ValueError('Expected 23 reserved demo profiles')
        with db:
            db.execute('DELETE FROM users WHERE id NOT IN ('+','.join('?' for _ in keep)+')',keep)
            for table in ('sessions','challenges','identity_deletions','mutation_receipts','audit'):
                db.execute('DELETE FROM '+table)
            db.execute("DELETE FROM seed_runs WHERE namespace NOT LIKE 'conexia-manual15%' AND namespace NOT LIKE 'conexia-e2e-demo-v1%'")
            db.execute('DELETE FROM reports WHERE target NOT IN (SELECT id FROM posts UNION SELECT id FROM comments UNION SELECT id FROM users)')
            db.execute('DELETE FROM media WHERE id NOT IN (SELECT media FROM profile_media UNION SELECT media FROM post_media UNION SELECT media FROM posts WHERE media IS NOT NULL)')
        db.execute('VACUUM')
    finally:db.close()
    validate(destination,key)
    return hashlib.sha256(destination.read_bytes()).hexdigest()


def import_demo(source,destination,key):
    if os.environ.get('CONEXIA_ENV')!='demo' or os.environ.get('CONEXIA_MAINTENANCE')!='1':raise ValueError('Import is allowed only in demo maintenance mode')
    source,destination=Path(source).resolve(),Path(destination).resolve()
    if source==destination or destination.parent!=VOLUME:raise ValueError('Invalid import destination')
    validate(source,key)
    fingerprint=hashlib.sha256(source.read_bytes()).hexdigest()
    marker=destination.parent/'private/demo-import.sha256'
    if marker.exists():
        if marker.read_text().strip()!=fingerprint:raise ValueError('A different database was already imported')
        print('Demo already imported; no data overwritten.');return
    if destination.exists():
        existing=connect(destination)
        try:
            if existing.execute("SELECT 1 FROM sqlite_master WHERE name='users'").fetchone() and existing.execute('SELECT 1 FROM users LIMIT 1').fetchone():raise ValueError('Destination already contains users; refusing replacement')
        finally:existing.close()
        raise ValueError('Destination already exists; review it before first import')
    destination.parent.mkdir(exist_ok=True)
    backup(source,destination)
    validate(destination,key)
    marker.parent.mkdir(mode=0o700,exist_ok=True)
    with marker.open('x') as handle:handle.write(fingerprint)
    print('23 demo identities imported; integrity and encrypted captures validated.')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('operation',choices=['export','import'])
    parser.add_argument('--source',required=True)
    parser.add_argument('--destination',required=True)
    args=parser.parse_args()
    raw=os.environ.get('CONEXIA_REVIEW_KEY')
    key=raw.encode() if raw else Path(os.environ.get('CONEXIA_REVIEW_KEY_FILE',str(Path.home()/'AppData/Local/Conexia/review.key'))).read_bytes().strip()
    if args.operation=='export':
        print('Demo export prepared. SHA256:',export_demo(args.source,args.destination,key))
    else:import_demo(args.source,args.destination,key)
