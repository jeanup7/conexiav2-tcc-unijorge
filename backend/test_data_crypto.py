import base64
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from data_crypto import DataCrypto, CryptoError, b64, PREFIX
from repository import Repository
from migrate_data_crypto import migrate, inspect
import test_family

def config():
    return {'active':{'messages':'v1','pii':'v1'},'keys':{p:{'v1':b64(AESGCM.generate_key(bit_length=256))} for p in ('messages','pii')}}

class EncryptedFamilyTests(test_family.FamilyTests):
    def setUp(self):
        env=patch.dict(os.environ,{'CONEXIA_DATA_KEYS':json.dumps(config())})
        env.start();self.addCleanup(env.stop)
        super().setUp()

class DataCryptoTests(unittest.TestCase):
    def test_private_key_generator_rotation_and_no_overwrite(self):
        import subprocess,sys
        from dotenv import dotenv_values
        script=Path(__file__).with_name('generate_data_keys.py')
        with tempfile.TemporaryDirectory() as folder:
            first=Path(folder)/'v1.env';second=Path(folder)/'v2.env'
            made=subprocess.run([sys.executable,str(script),'--output',str(first)],capture_output=True,text=True)
            self.assertEqual(made.returncode,0)
            old=json.loads(dotenv_values(first)['CONEXIA_DATA_KEYS'])
            self.assertNotIn(old['keys']['messages']['v1'],made.stdout+made.stderr)
            rotated=subprocess.run([sys.executable,str(script),'--rotate-from',str(first),'--output',str(second)],capture_output=True,text=True)
            self.assertEqual(rotated.returncode,0)
            new=json.loads(dotenv_values(second)['CONEXIA_DATA_KEYS'])
            self.assertEqual(new['keys']['messages']['v1'],old['keys']['messages']['v1'])
            self.assertEqual(new['active']['messages'],'v2')
            DataCrypto(new)
            previous=first.read_bytes()
            again=subprocess.run([sys.executable,str(script),'--output',str(first)],capture_output=True,text=True)
            self.assertNotEqual(again.returncode,0);self.assertEqual(first.read_bytes(),previous)
    def setUp(self):
        self.cfg=config();self.crypto=DataCrypto(self.cfg)
        self.r=Repository(':memory:',cryptor=self.crypto);self.addCleanup(self.r.db.close)
    def seed(self,r):
        for uid in ('a','b'):
            r.execute('INSERT INTO users(id,email,password,name,birth,verified) VALUES(?,?,?,?,?,1)',(uid,uid+'@example.com','unused',uid,'1990-05-23'))
        r.execute("INSERT INTO messages VALUES('m','a','b','Segredo privado',123.5,0)")
    def test_ciphertext_unique_nonce_tag_context_and_personal_data(self):
        self.seed(self.r)
        raw=dict(self.r.db.execute("SELECT * FROM messages WHERE id='m'").fetchone())
        self.assertNotIn('Segredo privado',raw['text']);item=json.loads(raw['text'][5:])
        self.assertEqual(len(base64.b64decode(item['tag'])),16)
        self.assertEqual(item['key_version'],'v1')
        self.assertEqual(self.crypto.message(raw)['text'],'Segredo privado')
        raw['recipient']='a'
        with self.assertRaises(CryptoError):self.crypto.message(raw)
        raw['recipient']='b';item['tag']=b64(bytes(16));raw['text']=PREFIX+json.dumps(item)
        with self.assertRaises(CryptoError):self.crypto.message(raw)
        self.assertNotIn('1990-05-23',self.r.db.execute("SELECT birth FROM users WHERE id='a'").fetchone()[0])
        self.assertEqual(self.r.one("SELECT * FROM users WHERE id='a'")['birth'],'1990-05-23')
        self.assertEqual(self.r.one("SELECT email FROM users WHERE id='a'")['email'],'a@example.com')
        a=self.crypto.encrypt(self.r.db,'messages',['x'],'same');b=self.crypto.encrypt(self.r.db,'messages',['x'],'same')
        self.assertNotEqual(json.loads(a[5:])['nonce'],json.loads(b[5:])['nonce'])
    def test_nonce_collision_cannot_be_reused(self):
        with patch('data_crypto.secrets.token_bytes',return_value=bytes(12)):
            self.crypto.encrypt(self.r.db,'messages',['x'],'a')
            with self.assertRaises(CryptoError):self.crypto.encrypt(self.r.db,'messages',['x'],'b')
    def test_migration_rotation_reopen_and_wrong_keys_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'CONEXIA_MAINTENANCE':'1'}):
            path=Path(folder)/'db';r=Repository(str(path));self.seed(r);r.db.close()
            result=migrate(path,Path(folder)/'backup1',self.crypto)
            self.assertEqual(result['plaintext'],0)
            r=Repository(str(path),cryptor=self.crypto)
            raw=dict(r.db.execute('SELECT * FROM messages').fetchone());r.db.close()
            cfg=json.loads(json.dumps(self.cfg))
            for purpose in cfg['keys']:
                cfg['keys'][purpose]['v2']=b64(AESGCM.generate_key(bit_length=256));cfg['active'][purpose]='v2'
            rotated=DataCrypto(cfg);migrate(path,Path(folder)/'backup2',rotated)
            r=Repository(str(path),cryptor=rotated)
            new=dict(r.db.execute('SELECT * FROM messages').fetchone());r.db.close()
            self.assertEqual(rotated.message(new)['text'],'Segredo privado')
            self.assertEqual(json.loads(new['text'][5:])['key_version'],'v2')
            self.assertNotEqual(new['text'],raw['text'])
            with self.assertRaises(CryptoError):Repository(str(path))
            bad=config()
            with self.assertRaises(CryptoError):Repository(str(path),cryptor=DataCrypto(bad))
            self.assertNotIn(b'Segredo privado',path.read_bytes())
    def test_unauthorized_message_never_decrypts_and_export_still_works(self):
        from test_service import SafetyTests
        from service import Service
        api=Service(self.r,development=True)
        helper=SafetyTests();helper.repo=self.r;helper.api=api
        a=helper.register('a@example.com','Alice');b=helper.register('b@example.com','Beto');c=helper.register('c@example.com','Carol')
        helper.a=a;helper.b=b;helper.connect()
        for user in (a,b):helper.call('PATCH','/me',{'messages':True},user)
        mid=helper.call('POST','/messages/'+b['user']['id'],{'text':'Só participantes'})['id']
        with patch.object(self.crypto,'message',wraps=self.crypto.message) as decrypt:
            from security import ApiError
            with self.assertRaises(ApiError):helper.call('GET','/messages/'+a['user']['id'],session=c)
            decrypt.assert_not_called()
            self.assertEqual(helper.call('GET','/messages/'+b['user']['id'])['items'][0]['text'],'Só participantes')
        self.assertEqual(helper.call('GET','/me/export')['messages'][0]['text'],'Só participantes')
        rid=helper.call('POST','/reports',{'target':mid,'reason':'Análise solicitada pelo participante.','category':'other'},session=b)['id']
        evidence=self.r.db.execute('SELECT evidence FROM report_context WHERE report=?',(rid,)).fetchone()[0]
        self.assertNotIn('Só participantes',evidence)
        self.r.execute('INSERT INTO administrators VALUES(?)',(a['user']['id'],))
        report=helper.call('GET','/admin/reports')['items'][0]
        self.assertEqual(report['content'],'Só participantes')

if __name__=='__main__':unittest.main()
