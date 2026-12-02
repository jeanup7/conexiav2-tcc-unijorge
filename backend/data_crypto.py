"""Versioned AES-256-GCM envelopes. Keys never enter SQLite or log messages."""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX='cxg1:'

class CryptoError(ValueError):
    def __init__(self):super().__init__('Protected data unavailable or integrity validation failed')

def b64(value):return base64.b64encode(value).decode('ascii')
def unb64(value):return base64.b64decode(value,validate=True)

class DataCrypto:
    def __init__(self,config):
        try:
            self.active=config['active'];self.keys={}
            for purpose in ('messages','pii'):
                self.keys[purpose]={}
                for version,value in config['keys'][purpose].items():
                    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,32}',version):raise ValueError()
                    key=unb64(value)
                    if len(key)!=32:raise ValueError()
                    self.keys[purpose][version]=key
                if self.active[purpose] not in self.keys[purpose]:raise ValueError()
            values=[v for ring in self.keys.values() for v in ring.values()]
            if len(set(values))!=len(values):raise ValueError()
        except Exception:raise CryptoError() from None

    @classmethod
    def environment(cls):
        mode=os.environ.get('CONEXIA_DATA_ENCRYPTION')
        if mode not in (None,'required','disabled'):raise CryptoError()
        raw=os.environ.get('CONEXIA_DATA_KEYS')
        if raw and mode=='disabled':raise CryptoError()
        if not raw:
            if os.environ.get('CONEXIA_DATA_ENCRYPTION')=='required':raise CryptoError()
            return None
        try:
            result=cls(json.loads(raw))
            review=os.environ.get('CONEXIA_REVIEW_KEY')
            path=os.environ.get('CONEXIA_REVIEW_KEY_FILE')
            if not review and path and Path(path).is_file():review=Path(path).read_text().strip()
            if review and base64.urlsafe_b64decode(review) in [k for ring in result.keys.values() for k in ring.values()]:raise CryptoError()
            return result
        except Exception:raise CryptoError() from None

    def bind(self,db):
        db.executescript('''CREATE TABLE IF NOT EXISTS crypto_policy(id INTEGER PRIMARY KEY CHECK(id=1),required INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS crypto_versions(purpose TEXT,version TEXT,fingerprint TEXT NOT NULL,PRIMARY KEY(purpose,version));
        CREATE TABLE IF NOT EXISTS crypto_nonces(fingerprint TEXT,nonce BLOB,PRIMARY KEY(fingerprint,nonce));''')
        for purpose,ring in self.keys.items():
            for version,key in ring.items():
                fp=hashlib.sha256(key).hexdigest()
                old=db.execute('SELECT fingerprint FROM crypto_versions WHERE purpose=? AND version=?',(purpose,version)).fetchone()
                if old and old[0]!=fp:raise CryptoError()
                db.execute('INSERT OR IGNORE INTO crypto_versions VALUES(?,?,?)',(purpose,version,fp))
        db.execute('INSERT OR REPLACE INTO crypto_policy VALUES(1,1)')
        db.commit()

    def encrypt(self,db,purpose,context,value):
        version=self.active[purpose];key=self.keys[purpose][version]
        fp=hashlib.sha256(key).hexdigest()
        # Ledger uniqueness is enforced for the actual key, not just its alias.
        for _ in range(10):
            nonce=secrets.token_bytes(12)
            try:db.execute('INSERT INTO crypto_nonces VALUES(?,?)',(fp,nonce));break
            except sqlite3.IntegrityError:continue
        else:raise CryptoError()
        aad=json.dumps(['conexia',1,purpose,version,*context],separators=(',',':')).encode()
        payload=AESGCM(key).encrypt(nonce,value.encode('utf-8'),aad)
        return PREFIX+json.dumps(dict(key_version=version,nonce=b64(nonce),ciphertext=b64(payload[:-16]),tag=b64(payload[-16:])),separators=(',',':'))

    def decrypt(self,purpose,context,value):
        try:
            if not isinstance(value,str) or not value.startswith(PREFIX):raise CryptoError()
            item=json.loads(value[len(PREFIX):]);version=item['key_version']
            nonce=unb64(item['nonce']);tag=unb64(item['tag'])
            if len(nonce)!=12 or len(tag)!=16:raise CryptoError()
            aad=json.dumps(['conexia',1,purpose,version,*context],separators=(',',':')).encode()
            return AESGCM(self.keys[purpose][version]).decrypt(nonce,unb64(item['ciphertext'])+tag,aad).decode('utf-8')
        except Exception:raise CryptoError() from None

    def protect(self,db,purpose,context,value):
        if value.startswith(PREFIX):
            self.decrypt(purpose,context,value)
            return value
        return self.encrypt(db,purpose,context,value)

    def birth(self,uid,value):return self.decrypt('pii',['users',uid,'birth'],value)

    def install(self,db):
        db.create_function('private_birth',2,self.birth)
        db.create_function('protect_birth',2,lambda uid,v:self.protect(db,'pii',['users',uid,'birth'],v))
        db.create_function('protect_civil',2,lambda uid,v:self.protect(db,'pii',['guardian_links',uid,'child_name'],v))
        db.create_function('protect_message',5,lambda mid,sender,recipient,created,v:self.protect(db,'messages',['messages',mid,sender,recipient,float(created)],v))
        db.create_function('protect_evidence',2,lambda rid,v:self.protect(db,'messages',['report_context',rid],v))
        for table,pk,column,expr in (
            ('users','id','birth','protect_birth(NEW.id,NEW.birth)'),
            ('guardian_links','child','child_name','protect_civil(NEW.child,NEW.child_name)'),
            ('messages','id','text','protect_message(NEW.id,NEW.sender,NEW.recipient,NEW.created,NEW.text)')):
            for event in ('INSERT','UPDATE'):
                # Pre-encoded values authenticate against row context on reads.
                db.executescript(f'''CREATE TRIGGER IF NOT EXISTS crypto_{table}_{event.lower()} AFTER {event} ON {table}
                WHEN substr(NEW.{column},1,5)!='{PREFIX}' BEGIN
                  UPDATE {table} SET {column}={expr} WHERE {pk}=NEW.{pk}; END;''')
        db.commit()
        for event in ('INSERT','UPDATE'):
            db.executescript(f'''CREATE TRIGGER IF NOT EXISTS crypto_evidence_{event.lower()} AFTER {event} ON report_context
            WHEN NEW.target_type='message' AND NEW.evidence IS NOT NULL AND substr(NEW.evidence,1,5)!='{PREFIX}' BEGIN
              UPDATE report_context SET evidence=protect_evidence(NEW.report,NEW.evidence) WHERE report=NEW.report; END;''')
        db.commit()

    def message(self,row):
        result=dict(row)
        result['text']=self.decrypt('messages',['messages',row['id'],row['sender'],row['recipient'],float(row['created'])],row['text'])
        return result
