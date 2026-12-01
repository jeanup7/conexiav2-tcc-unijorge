import asyncio
import unittest
from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer
from cryptography.fernet import Fernet
from demo_accounts import BATCH
from enrollment_review import ReviewVault
from production import Application
from realtime import create_server
from repository import Repository
from security import ApiError
from seed_demo_e2e import seed
from service import Service


class Gateway:
    revoked=False
    def verify(self,bearer):
        if bearer=='invalid' or (self.revoked and bearer=='real'):
            raise ApiError(401,'Invalid token')
        return dict(uid=bearer,email=bearer+'@example.com',email_verified=True,
                    **({'qa_fixture':BATCH} if bearer.startswith(BATCH) else {}))
    def verified_email(self,uid):return True


class RealtimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repo=Repository(':memory:')
        self.gateway=Gateway()
        vault=ReviewVault(Fernet.generate_key())
        self.manifest=seed(self.repo,vault)
        self.service=Service(self.repo,firebase=self.gateway,administration=True,review_required=True,review_vault=vault)
        self.service.allow_demo=True
        self.client=TestClient(TestServer(create_server(Application(self.service,{'https://conexiabeta2.web.app'}))))
        await self.client.start_server()
        self.real=(await self.rest('POST','/auth/firebase',{'name':'Patrícia','birth':'1990-01-01'}))['user']['id']

    async def asyncTearDown(self):
        await self.client.close()
        self.repo.db.close()

    async def rest(self,method,path,body=None,actor='real',status=200):
        response=await self.client.request(method,path,json=body,headers={'Authorization':'Bearer '+actor})
        data=await response.json()
        self.assertEqual(response.status,status,data)
        return data

    async def socket(self,actor):
        ws=await self.client.ws_connect('/sync',headers={'Origin':'https://conexiabeta2.web.app'})
        await ws.send_json({'token':actor})
        self.assertEqual(await ws.receive_json(timeout=3),{'type':'invalidate'})
        return ws

    async def notice(self,*sockets):
        for ws in sockets:self.assertEqual((await ws.receive_json(timeout=3))['type'],'invalidate')

    async def test_web_and_two_mobile_sessions_receive_committed_social_changes(self):
        admin=BATCH+'-admin'
        a,b,c=await self.socket(admin),await self.socket('real'),await self.socket('real')
        await self.rest('PATCH','/me',{'name':'Patrícia','messages':True})
        await self.notice(a,b,c)
        await self.rest('POST','/contacts',{'target':self.real},admin)
        await self.notice(a,b,c)
        await self.rest('POST','/contacts/approve',{'target':admin})
        await self.notice(a,b,c)
        post=(await self.rest('POST','/posts',{'text':'Publicado pelo celular.'}))['id']
        await self.notice(a,b,c)
        feed=await self.rest('GET','/posts',actor=admin)
        self.assertIn(post,[p['id'] for p in feed['items']])
        await self.rest('POST','/posts/'+post+'/like',{'liked':True},admin)
        await self.notice(a,b,c)
        await self.rest('POST','/posts/'+post+'/comments',{'text':'Comentário na Web.'},admin)
        await self.notice(a,b,c)
        self.assertTrue((await self.rest('GET','/notifications'))['items'])
        await self.rest('POST','/messages/'+self.real,{'text':'Mensagem entre dispositivos.'},admin)
        await self.notice(a,b,c)
        self.assertEqual('Mensagem entre dispositivos.',(await self.rest('GET','/messages/'+admin))['items'][-1]['text'])
        await self.rest('POST','/stories',{'text':'Recorte sincronizado.'})
        await self.notice(a,b,c)
        self.assertTrue((await self.rest('GET','/stories',actor=admin))['items'])

    async def test_admin_suspension_and_enrollment_reach_open_sessions(self):
        admin=BATCH+'-admin'
        ws=await self.socket('real')
        await self.rest('PATCH','/admin/users/'+self.real,{'status':'suspended','reason':'Teste isolado de sincronização.'},admin)
        await self.notice(ws)
        self.assertEqual('suspended',(await self.rest('GET','/me'))['accountStatus'])
        await self.rest('GET','/posts',status=403)
        pending=await self.socket(BATCH+'-pending')
        rid=self.manifest['cases']['pending']
        await self.rest('GET',f'/admin/enrollments/{rid}/photo',actor=admin)
        await self.rest('POST',f'/admin/enrollments/{rid}/decision',dict(action='approved',reason='Teste com captura sintética.',captureUsable=True,dataReviewed=True),admin)
        await self.notice(pending)
        self.assertTrue((await self.rest('GET','/me',actor=BATCH+'-pending'))['approved'])

    async def test_origin_authentication_revocation_and_reconnect(self):
        response=await self.client.get('/sync',headers={'Origin':'https://evil.example'})
        self.assertEqual(response.status,403)
        response=await self.client.get('/sync?token=secret')
        self.assertEqual(response.status,403)
        bad=await self.client.ws_connect('/sync')
        await bad.send_json({'token':'invalid'})
        self.assertEqual((await bad.receive(timeout=3)).type,WSMsgType.CLOSE)
        ws=await self.socket('real')
        await ws.close()
        ws=await self.socket('real') # reconnect always invalidates missed changes
        self.gateway.revoked=True
        await self.rest('POST','/posts',{'text':'Mudança para revalidar token.'},BATCH+'-admin')
        self.assertEqual((await ws.receive(timeout=3)).type,WSMsgType.CLOSE)

    async def test_failed_mutation_does_not_publish_and_views_do_not_loop(self):
        ws=await self.socket('real')
        revision=getattr(self.service,'sync_revision',None)
        await self.rest('POST','/posts',{'text':''},status=400)
        self.assertEqual(getattr(self.service,'sync_revision',None),revision)
        # REST reads do not emit events, nor does the initial socket refresh.
        await self.rest('GET','/me')
        with self.assertRaises(asyncio.TimeoutError):await ws.receive_json(timeout=0.5)
        await self.rest('GET','/profiles/'+BATCH+'-child',status=404)

    async def test_comment_event_is_targeted_and_does_not_expose_private_post(self):
        owner=await self.socket('real')
        stranger=await self.socket(BATCH+'-admin')
        pid=(await self.rest('POST','/posts',{'text':'Private post.'}))['id']
        await self.notice(owner,stranger)
        await self.rest('POST',f'/posts/{pid}/comments',{'text':'A comment.'})
        self.assertEqual(await owner.receive_json(timeout=3),{'type':'invalidate','posts':[pid]})
        with self.assertRaises(asyncio.TimeoutError):await stranger.receive_json(timeout=0.7)
        state=await self.rest('GET',f'/posts/{pid}/state')
        self.assertEqual(state['comments'],1)
        await self.rest('GET',f'/posts/{pid}/state',actor=BATCH+'-admin',status=404)


if __name__=='__main__':unittest.main()
