import io
import json
import tempfile
import unittest
from pathlib import Path
from production import Application, PersistentService, settings
from repository import Repository
from security import ApiError
from test_school import Identity


class ProductionTests(unittest.TestCase):
    def test_spark_mode_does_not_require_bucket_and_rejects_unknown_storage(self):
        config=self.config()|{'CONEXIA_MEDIA_STORAGE':'sqlite'}
        del config['CONEXIA_MEDIA_BUCKET']
        settings(config)
        with self.assertRaises(ValueError):settings(config|{'CONEXIA_MEDIA_STORAGE':'firebase'})
        with self.assertRaises(ValueError):settings(config|{'CONEXIA_MEDIA_STORAGE':'typo'})

    def test_sqlite_factory_uploads_private_media_and_rejects_cloud_references(self):
        import os,base64
        from unittest.mock import patch
        from cryptography.fernet import Fernet
        from production import create_application
        from seed_demo_e2e import picture
        with tempfile.TemporaryDirectory() as folder:
            key=Path(folder)/'review.key';key.write_bytes(Fernet.generate_key())
            config=self.config()|dict(CONEXIA_MEDIA_STORAGE='sqlite',DATABASE_PATH=str(Path(folder)/'data.sqlite3'),CONEXIA_REVIEW_KEY_FILE=str(key))
            del config['CONEXIA_MEDIA_BUCKET']
            with patch.dict(os.environ,config,clear=True),patch('production.FirebaseIdentity',return_value=Identity()),patch('media_storage.FirebaseMediaStorage') as cloud:
                app=create_application()
                try:
                    s=app.service
                    profile=s.dispatch('POST','/auth/firebase',dict(name='Adult',birth='1990-01-01'),'adult')['user']
                    media=s.dispatch('POST','/media',dict(mime='image/jpeg',data=base64.b64encode(picture('TEST',1)).decode()),'adult')['id']
                    self.assertIsNone(s.media_storage)
                    self.assertTrue(s.repo.one('SELECT length(data) n FROM media WHERE id=?',(media,))['n'])
                    self.assertEqual(s.repo.rows('SELECT * FROM media_uploads'),[])
                    self.assertTrue(s.dispatch('GET','/media/'+media,{},'adult')['data'])
                    s.repo.execute('INSERT INTO media_objects VALUES(?,?,?,?,?,?)',(media,'bucket','object','1',100,'digest'))
                    cloud.assert_not_called()
                finally:s.repo.db.close();s._limit_db.close()
                with self.assertRaisesRegex(ValueError,'cloud objects'):create_application()
    def test_demo_access_is_explicit_and_does_not_return_passwords(self):
        s=self.service()
        class DemoIdentity(Identity):
            def verify(self,bearer):return super().verify(bearer)|{'qa_fixture':'conexia-manual15-v1'}
        s.firebase=DemoIdentity()
        with self.assertRaises(ApiError):s.dispatch('GET','/demo/accounts',{})
        s.allow_demo=True
        profile=s.dispatch('POST','/auth/firebase',{'name':'Demo','birth':'1990-01-01'},'conexia-manual15-v1-01')['user']
        self.assertTrue(profile['isDemo'])
        result=s.dispatch('GET','/demo/accounts',{})['items']
        self.assertEqual(len(result),1)
        self.assertNotIn('password',result[0])
        with self.assertRaises(ApiError):s.dispatch('POST','/auth/firebase',{'name':'Wrong','birth':'1990-01-01'},'conexia-manual15-v1-99')
    def test_release_config_rejects_local_urls_placeholders_and_extra_secrets(self):
        import runpy
        validate=runpy.run_path(str(Path(__file__).resolve().parent.parent/'scripts/build_web_release.py'))['validate']
        config=dict(API_URL='https://api.example.org',FIREBASE_PROJECT_ID='prod',FIREBASE_API_KEY='public',
                    FIREBASE_APP_ID='app',FIREBASE_MESSAGING_SENDER_ID='123',FIREBASE_AUTH_DOMAIN='auth.example.org')
        validate(config)
        for values in [dict(API_URL='http://localhost:8080'),dict(API_URL='https://user:secret@example.org'),
                       dict(FIREBASE_PROJECT_ID='your-project'),dict(PASSWORD='private')]:
            with self.subTest(values=values),self.assertRaises(ValueError):validate(config|values)

    def test_waitress_serves_real_http_and_safe_health(self):
        import threading
        import urllib.request
        from waitress import create_server
        channels={}
        server=create_server(Application(self.service(),set()),map=channels,host='127.0.0.1',port=0,asyncore_loop_timeout=.1)
        thread=threading.Thread(target=server.run,daemon=True);thread.start()
        try:
            with urllib.request.urlopen('http://127.0.0.1:'+str(server.effective_port)+'/health',timeout=5) as response:
                self.assertEqual(response.status,200)
                self.assertFalse(json.load(response)['development'])
        finally:
            server.task_dispatcher.shutdown()
            for channel in list(channels.values()):channel.close()
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())

    def config(self):
        return dict(CONEXIA_ENV='production',FIREBASE_PROJECT_ID='project',DATABASE_PATH=str(Path.cwd()/'db.sqlite3'),
                    CONEXIA_REVIEW_KEY_FILE=str(Path.cwd()/'key'),CONEXIA_MEDIA_BUCKET='private',ALLOWED_ORIGINS='https://app.example.org')

    def test_configuration_fails_closed(self):
        self.assertEqual(settings(self.config()),{'https://app.example.org'})
        for values in [dict(CONEXIA_DEV='1'),dict(ALLOWED_ORIGINS='http://localhost:5300'),
                       dict(ALLOWED_ORIGINS='https://app.example.org/path'),dict(CONEXIA_REVIEW_REQUIRED='0'),
                       dict(CONEXIA_INTEGRATION_TEST='1'),dict(DATABASE_PATH='relative.db'),
                       dict(CONEXIA_VISION_MODELS='models'),dict(ALLOWED_ORIGINS='*')]:
            with self.subTest(values=values),self.assertRaises(ValueError):settings(self.config()|values)

    def service(self, rate_path=':memory:'):
        repo=Repository(':memory:');self.addCleanup(repo.db.close)
        s=PersistentService(repo,firebase=Identity(),administration=True,rate_limit_path=rate_path)
        self.addCleanup(s._limit_db.close)
        return s

    def test_limit_survives_restart_and_business_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            path=str(Path(folder)/'limits.sqlite3')
            s=self.service(path)
            try:
                with s.repo.transaction():
                    s.limit(('login','actor'),1,60)
                    raise ApiError(401,'Rejected')
            except ApiError:pass
            other=self.service(path)
            with self.assertRaises(ApiError) as caught:other.limit(('login','actor'),1,60)
            self.assertEqual(caught.exception.status,429)
            other._limit_db.close();s._limit_db.close()

    def test_production_admin_is_independent_from_development_and_client_flags(self):
        s=self.service()
        profile=s.dispatch('POST','/auth/firebase',{'name':'Adult','birth':'1990-01-01'},'adult')['user']
        self.assertFalse(profile['isAdmin'])
        with self.assertRaises(ApiError):s.dispatch('GET','/admin/summary',{},'adult')
        s.repo.execute('INSERT INTO administrators VALUES(?)',(profile['id'],))
        self.assertTrue(s.dispatch('GET','/me',{},'adult')['isAdmin'])
        s.dispatch('GET','/admin/summary',{},'adult')
        with self.assertRaises(ApiError):s.dispatch('POST','/auth/login',{},'')

    def test_qa_identity_is_rejected_before_local_registration(self):
        s=self.service()
        class QAIdentity(Identity):
            def verify(self,bearer):return super().verify(bearer)|{'qa_fixture':'reserved-fixture'}
        s.firebase=QAIdentity()
        with self.assertRaises(ApiError) as error:s.dispatch('POST','/auth/firebase',{'name':'QA','birth':'1990-01-01'},'qa')
        self.assertEqual(error.exception.status,403)
        self.assertEqual(s.repo.rows('SELECT * FROM users'),[])

    def test_wsgi_reuses_validation_cors_and_safe_errors(self):
        app=Application(self.service(),{'https://app.example.org'})
        def call(method='GET',path='/health',body=b'',origin='https://app.example.org'):
            result=[]
            response=app(dict(REQUEST_METHOD=method,PATH_INFO=path,QUERY_STRING='',REMOTE_ADDR='client',
                              HTTP_ORIGIN=origin,CONTENT_LENGTH=str(len(body)),CONTENT_TYPE='application/json',
                              **{'wsgi.input':io.BytesIO(body)}),lambda status,headers:result.extend([status,dict(headers)]))
            return result,json.loads(b''.join(response)) if method!='OPTIONS' else None
        headers,data=call()
        self.assertEqual(headers[0],'200 OK');self.assertFalse(data['development'])
        self.assertEqual(headers[1]['Cache-Control'],'no-store')
        self.assertEqual(call(origin='https://evil.example')[0][0],'403 Forbidden')
        self.assertEqual(call('POST','/auth/firebase',b'{"x":1,"x":2}')[0][0],'400 Bad Request')
        self.assertEqual(call('PUT')[0][0],'405 Method Not Allowed')
        self.assertEqual(call('OPTIONS')[0][0],'204 No Content')


if __name__=='__main__':unittest.main()
