import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from cryptography.fernet import Fernet
from cloud_data import export_demo,import_demo,validate
from enrollment_review import ReviewVault
from repository import Repository
from seed_demo_e2e import seed
from production import settings


class SetupTests(unittest.TestCase):
    def test_export_import_isolation_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source.sqlite3';out=root/'snapshot.sqlite3';volume=root/'data';volume.mkdir()
            key=Fernet.generate_key();repo=Repository(str(source))
            try:
                seed(repo,ReviewVault(key))
                for i in range(1,16):
                    uid=f'conexia-manual15-v1-{i:02}'
                    repo.execute('INSERT INTO users(id,email,password,name,birth) VALUES(?,?,?,?,?)',(uid,uid+'@example.test','unused','Demo','1990-01-01'))
                    repo.execute('INSERT INTO firebase_identities VALUES(?,?)',(uid,uid))
                repo.execute("INSERT INTO users(id,email,password,name,birth) VALUES('real','private@example.test','secret','Private person','1990-01-01')")
                repo.execute("INSERT INTO posts VALUES('real-post','real','PRIVATE PAYLOAD',NULL,0,1,NULL)")
                export_demo(source,out,key)
                self.assertEqual(repo.one('SELECT count(*) n FROM users')['n'],24)
            finally:repo.db.close()
            self.assertNotIn(b'PRIVATE PAYLOAD',out.read_bytes())
            with self.assertRaises(Exception):validate(out,Fernet.generate_key())
            target=volume/'conexia.sqlite3'
            with patch('cloud_data.VOLUME',volume),patch.dict(os.environ,{'CONEXIA_ENV':'demo','CONEXIA_MAINTENANCE':'1'}):
                import_demo(out,target,key)
                before=target.read_bytes();import_demo(out,target,key)
                self.assertEqual(before,target.read_bytes())
                check=sqlite3.connect(target)
                try:self.assertEqual(check.execute('SELECT count(*) FROM users').fetchone()[0],23)
                finally:check.close()
            with patch('cloud_data.VOLUME',volume),patch.dict(os.environ,{'CONEXIA_ENV':'production','CONEXIA_MAINTENANCE':'1'}):
                with self.assertRaises(ValueError):import_demo(out,target,key)

    def test_env_credentials_checked_without_exposing_content(self):
        from firebase_identity import FirebaseIdentity
        env={'FIREBASE_ADMIN_JSON':json.dumps({'type':'service_account','project_id':'wrong','private_key':'SUPERSECRET'})}
        with patch.dict(os.environ,env,clear=True),self.assertRaises(ValueError) as error:FirebaseIdentity('expected')
        self.assertNotIn('SUPERSECRET',str(error.exception))
        env['FIREBASE_ADMIN_JSON']='bad JSON SUPERSECRET'
        with patch.dict(os.environ,env,clear=True),self.assertRaises(ValueError):FirebaseIdentity('expected')

    def test_env_review_key_is_supported_without_key_file(self):
        config=dict(CONEXIA_ENV='demo',CONEXIA_DEV='0',FIREBASE_PROJECT_ID='project',CONEXIA_MEDIA_STORAGE='sqlite',
                    DATABASE_PATH=str(Path.cwd()/'data.sqlite3'),CONEXIA_REVIEW_KEY=Fernet.generate_key().decode(),ALLOWED_ORIGINS='https://app.example.org')
        self.assertEqual(settings(config),{'https://app.example.org'})
