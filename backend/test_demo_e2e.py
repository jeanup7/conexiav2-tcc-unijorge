import base64
import unittest
from cryptography.fernet import Fernet
from demo_accounts import BATCH, SPECS
from enrollment_review import ReviewVault, VERSION
from repository import Repository
from service import Service
from security import ApiError
from seed_demo_e2e import seed, picture


class Identity:
    def verify(self,bearer):
        return dict(uid=bearer,email=bearer.removeprefix(BATCH+'-')+'.e2e.demo@example.com',
                    email_verified=not bearer.endswith('-unverified'),qa_fixture=BATCH)
    def verified_email(self,uid):return True


class DemoE2ETests(unittest.TestCase):
    def setUp(self):
        self.r=Repository(':memory:');self.addCleanup(self.r.db.close)
        self.vault=ReviewVault(Fernet.generate_key());self.manifest=seed(self.r,self.vault)
        self.s=Service(self.r,firebase=Identity(),administration=True,review_required=True,review_vault=self.vault)
        self.s.allow_demo=True
    def call(self,method,path,data=None,role='child'):
        return self.s.dispatch(method,path,data or {},BATCH+'-'+role,ip=role)
    def test_roles_authentication_directory_and_isolation(self):
        accounts=self.s.dispatch('GET','/demo/accounts',{})['items']
        self.assertEqual(len(accounts),8)
        self.assertEqual(len({a['role'] for a in accounts}),8)
        self.assertTrue(all(a['isDemo'] and 'password' not in a for a in accounts))
        for role,*_ in SPECS:
            me=self.call('GET','/me',role=role)
            self.assertTrue(me['isDemo']);self.assertEqual(me['isAdmin'],role=='admin')
        with self.assertRaises(ApiError):self.call('GET','/admin/summary')
        for role in ('pending','correction','unverified','suspended'):
            with self.subTest(role=role),self.assertRaises(ApiError):self.call('GET','/posts',role=role)
        self.s.allow_demo=False
        with self.assertRaises(ApiError):self.call('GET','/me')
    def test_child_social_media_supervision_and_tutor(self):
        posts=self.call('GET','/posts')['items'];self.assertGreaterEqual(len(posts),12)
        self.assertTrue(any(len(p['mediaItems'])>1 for p in posts))
        self.assertEqual(len(self.call('GET','/stories')['items']),3)
        self.assertEqual(len(self.call('GET','/conversations')['items']),3)
        messages=self.call('GET','/messages/'+BATCH+'-guardian')['items']
        self.assertEqual(len(messages),12)
        media=self.call('POST','/media',{'mime':'image/jpeg','data':base64.b64encode(picture('UPLOAD TEST',1)).decode()})['id']
        created=self.call('POST','/posts',{'text':'DEMO upload integrado','category':'art','mediaItems':[media]})['id']
        self.call('POST','/posts/'+created+'/comments',{'text':'DEMO comentário de teste'})
        self.assertTrue(self.call('GET','/notifications')['items'])
        self.assertTrue(self.call('GET','/blocks')['items'])
        self.assertTrue(self.call('GET','/guardian/children',role='guardian')['items'])
        students=self.call('GET','/school/students',role='tutor')['items']
        self.assertEqual(len(students),1)
        activity=self.call('GET','/school/children/'+BATCH+'-child/activity',role='tutor')
        self.assertEqual(activity['total'],24)
        self.assertEqual(activity['simulatedCount'],24)
    def test_demo_connects_to_non_demo_identity_without_privacy_bypass(self):
        original=self.s.firebase.verify
        self.s.firebase.verify=lambda bearer: dict(uid='real-test',email='real-test@example.com',email_verified=True) if bearer=='real-test' else original(bearer)
        def real(method,path,data=None):
            return self.s.dispatch(method,path,data or {},'real-test',ip='real-test')
        person=real('POST','/auth/firebase',{'name':'Patrícia','birth':'1990-01-01'})['user']
        self.assertFalse(person['isDemo'])
        self.assertEqual([],self.call('GET','/profiles',{'q':'patricia'},role='admin')['items'])
        real('PATCH','/me',{'name':'Patrícia','private':False,'messages':True})
        self.assertEqual([person['id']],[p['id'] for p in self.call('GET','/profiles',{'q':'patricia'},role='admin')['items']])
        self.call('POST','/contacts',{'target':person['id']},role='admin')
        self.assertEqual('approved',real('POST','/contacts/approve',{'target':BATCH+'-admin'})['status'])
        self.call('PATCH','/me',{'name':'Rafael Almeida Demo','messages':True},role='admin')
        self.call('POST','/messages/'+person['id'],{'text':'Olá, conexão de teste.'},role='admin')
        self.assertEqual('Olá, conexão de teste.',real('GET','/messages/'+BATCH+'-admin')['items'][0]['text'])
        post=real('POST','/posts',{'text':'Publicação para validar a integração.'})['id']
        self.call('POST','/posts/'+post+'/like',role='admin')
        self.call('POST','/posts/'+post+'/comments',{'text':'Integração funcionando.'},role='admin')
        real('POST','/blocks',{'target':BATCH+'-admin'})
        self.assertEqual([],self.call('GET','/profiles',{'q':'patricia'},role='admin')['items'])
        with self.assertRaises(ApiError):self.call('POST','/messages/'+person['id'],{'text':'Bloqueado.'},role='admin')
    def test_admin_review_photo_decision_and_moderation(self):
        self.assertEqual(len(self.call('GET','/admin/reports',role='admin')['items']),2)
        rid=self.manifest['cases']['pending']
        photo=self.call('GET',f'/admin/enrollments/{rid}/photo',role='admin')
        self.assertEqual(photo['mime'],'image/jpeg')
        self.call('POST',f'/admin/enrollments/{rid}/decision',dict(action='approved',reason='QA: análise de imagem sintética para validar a integração.',captureUsable=True,dataReviewed=True),role='admin')
        self.assertTrue(self.call('GET','/me',role='pending')['approved'])
        self.assertEqual(self.r.rows('SELECT * FROM review_photos'),[])
        self.call('PATCH','/admin/reports/'+BATCH+'-report-0',{'action':'dismiss','reason':'QA: denúncia fictícia analisada.'},role='admin')
        self.call('PATCH','/admin/reports/'+BATCH+'-report-1',{'action':'remove','reason':'QA: remoção de conteúdo fictício.'},role='admin')
        self.call('PATCH','/admin/users/'+BATCH+'-suspended',{'status':'active','reason':'QA: reativação para teste.'},role='admin')
        self.assertTrue(self.call('GET','/posts',role='suspended'))
        self.assertEqual(seed(self.r,self.vault)['namespace'],BATCH)
        self.assertEqual(self.call('GET','/me',role='pending')['enrollmentState'],'approved')
    def test_correction_supports_resubmission_without_admin_bypass(self):
        ticket=self.call('POST','/enrollment/tickets',{'consent':True,'consentVersion':VERSION},role='correction')['id']
        result=self.call('POST','/enrollment/tickets/'+ticket,{'image':base64.b64encode(picture('RESUBMIT',3)).decode()},role='correction')
        self.assertIn('caseId',result)
        self.assertEqual(self.call('GET','/me',role='correction')['enrollmentState'],'pending')
        self.assertFalse(self.call('GET','/me',role='correction')['approved'])


if __name__=='__main__':unittest.main()
