"""Async WebSocket transport. Events invalidate views; REST remains authoritative.

One process/SQLite volume, as required by the existing deployment. No message,
profile, identifier or moderation payload is broadcast over the socket.
"""
import asyncio
import io
import time
from aiohttp import web
from security import ApiError


def create_server(application):
    service=application.service
    clients=set()
    by_user={}
    app=web.Application(client_max_size=7100000)
    requests=asyncio.Semaphore(16)

    def authenticate(bearer):
        with service.lock, service.repo.transaction():
            service._guardian_checks={}
            return service.user(bearer)['id']

    def notice(bearer,previous,current):
        with service.lock, service.repo.transaction():
            service._guardian_checks={}
            actor=service.user(bearer)
            events=list(getattr(service,'sync_events',[]))
            if previous is None or not events or previous<events[0][0]-1 or events[-1][0]!=current:
                return {'type':'invalidate'}
            changes=[pid for seq,pid in events if seq>previous]
            if None in changes:return {'type':'invalidate'}
            try:service.active(actor)
            except ApiError:return None
            visible=[]
            for pid in dict.fromkeys(changes):
                try:service.post(actor,pid)
                except ApiError:continue
                visible.append(pid)
            return {'type':'invalidate','posts':visible} if visible else None

    async def socket(request):
        # Browser WebSockets do not use CORS; explicitly enforce Origin here.
        if request.query_string or (request.headers.get('Origin') and request.headers['Origin'] not in application.origins):
            raise web.HTTPForbidden()
        def limit_connection():
            with service.lock:service.limit(('sync-open',request.remote),20,60)
        try:await asyncio.to_thread(limit_connection)
        except ApiError:raise web.HTTPTooManyRequests() from None
        if len(clients)>=200:raise web.HTTPServiceUnavailable()
        ws=web.WebSocketResponse(heartbeat=20,max_msg_size=8192,receive_timeout=65)
        await ws.prepare(request)
        clients.add(ws)
        uid=None
        try:
            # Token in first encrypted frame, never a URL/query parameter or log.
            auth=await asyncio.wait_for(ws.receive_json(),10)
            bearer=auth.get('token') if isinstance(auth,dict) else None
            if not isinstance(bearer,str) or not bearer or len(bearer)>8000:
                raise ValueError('Invalid authentication frame')
            uid=await asyncio.to_thread(authenticate,bearer)
            if by_user.get(uid,0)>=5:
                await ws.close(code=1008,message=b'Connection limit');return ws
            by_user[uid]=by_user.get(uid,0)+1
            registered=True
            revision=None
            checked=time.monotonic()
            while not ws.closed:
                current=getattr(service,'sync_revision',0)
                if current!=revision or time.monotonic()-checked>=25:
                    # Revalidate revocation/deletion before publishing each notice.
                    await asyncio.to_thread(authenticate,bearer)
                    checked=time.monotonic()
                    if current!=revision:
                        event=await asyncio.to_thread(notice,bearer,revision,current)
                        if event:await ws.send_json(event)
                        revision=current
                # No SQLite/network calls while idle. Mutations are coalesced.
                try:
                    frame=await asyncio.wait_for(ws.receive(),0.3)
                    if frame.type in (web.WSMsgType.CLOSE,web.WSMsgType.CLOSED,web.WSMsgType.ERROR):break
                    if frame.type==web.WSMsgType.TEXT:
                        # Only authentication is accepted; writes go through REST.
                        await ws.close(code=1008,message=b'Use REST for operations')
                except asyncio.TimeoutError:pass
        except (ApiError,ValueError,TypeError,asyncio.TimeoutError):
            await ws.close(code=1008,message=b'Authentication required')
        except (ConnectionError,RuntimeError):pass
        finally:
            clients.discard(ws)
            if uid and locals().get('registered'):
                by_user[uid]-=1
                if not by_user[uid]:del by_user[uid]
        return ws

    async def rest(request):
        raw=await request.read()
        env={'REQUEST_METHOD':request.method,'PATH_INFO':request.path,
             'QUERY_STRING':request.query_string,'REMOTE_ADDR':request.remote or 'unknown',
             'wsgi.input':io.BytesIO(raw),'CONTENT_LENGTH':str(len(raw)),
             'CONTENT_TYPE':request.content_type}
        for key in request.headers:
            values=request.headers.getall(key)
            if len(values)>1 and key.lower() in ('authorization','idempotency-key','content-length'):
                raise web.HTTPBadRequest()
            if key.lower() not in ('content-type','content-length'):
                env['HTTP_'+key.upper().replace('-','_')]=request.headers[key]
        def invoke():
            captured=[]
            body=b''.join(application(env,lambda status,headers:captured.append((status,headers))))
            return captured[0],body
        async with requests:
            (status,headers),body=await asyncio.to_thread(invoke)
        return web.Response(status=int(status.split()[0]),headers=headers,body=body)

    async def shutdown(_):
        await asyncio.gather(*(ws.close(code=1001,message=b'Server restarting') for ws in list(clients)))
    app.router.add_get('/sync',socket)
    app.router.add_route('*','/{path:.*}',rest)
    app.on_shutdown.append(shutdown)
    return app


def serve(application,host,port):
    # Access logs disabled: requests and authentication frames are never logged.
    web.run_app(create_server(application),host=host,port=port,access_log=None,print=None)
