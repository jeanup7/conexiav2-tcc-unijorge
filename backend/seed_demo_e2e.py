"""Reserved Firebase demo roles and an idempotent, integrated fictional fixture.

Run only with CONEXIA_DEV=1, FIREBASE_PROJECT_ID=conexiabeta2, QA_PASSWORD.
No existing accounts/decisions/passwords are reset. Secrets stay outside Git.
"""
import base64
import json
import os
import re
import sqlite3
import time
import urllib.request
from io import BytesIO
from pathlib import Path
from PIL import Image, ImageDraw
from demo_accounts import BATCH, SPECS
from enrollment_review import VERSION, ReviewVault
from repository import Repository
from security import password_hash, token


def picture(label,index):
    colors=['#236B56','#496BA3','#9F5A75','#B17A32','#497E88','#725D9A','#527B40','#9B5543']
    im=Image.new('RGB',(640,480),colors[index%len(colors)])
    draw=ImageDraw.Draw(im)
    draw.rounded_rectangle((40,50,600,420),radius=35,outline='white',width=5)
    draw.ellipse((220,110,410,300),outline='white',width=6)
    draw.text((70,350),'DEMO / SYNTHETIC - '+label,fill='white')
    out=BytesIO();im.save(out,format='JPEG');return out.getvalue()


def seed(repo,vault):
    previous=repo.one('SELECT manifest FROM seed_runs WHERE namespace=?',(BATCH,))
    if previous:return json.loads(previous['manifest'])
    now=time.time();ids={s[0]:BATCH+'-'+s[0] for s in SPECS}
    reason='QA SINTETICO: cenário fictício; imagem ilustrativa, sem reconhecimento facial ou comprovação de identidade.'
    with repo.transaction():
        for i,(role,label,name,birth,scenario) in enumerate(SPECS):
            uid=ids[role];mail=f'{role}.e2e.demo@example.com'
            existing=repo.one('SELECT id FROM users WHERE email=? OR id=?',(mail,uid))
            if existing:raise ValueError('Fixture parcial/conflitante. Nenhuma conta existente será sobrescrita.')
            repo.execute('INSERT INTO users(id,email,password,name,birth,verified,bio,private,messages) VALUES(?,?,?,?,?,?,?,?,1)',
                         (uid,mail,password_hash(token()),name,birth,int(role!='unverified'),'Perfil fictício. '+scenario,1))
            repo.execute('INSERT INTO firebase_identities VALUES(?,?)',(uid,uid))
            mid=uid+'-avatar';repo.execute('INSERT INTO media VALUES(?,?,?,?)',(mid,uid,'image/jpeg',picture(role,i)))
            repo.execute('INSERT INTO profile_media VALUES(?,?)',(uid,mid))
            repo.execute('INSERT INTO notifications VALUES(?,?,?,?)',(token(),uid,'DEMO: '+scenario,now-60*i))
        repo.execute('INSERT INTO administrators VALUES(?)',(ids['admin'],))
        cases={}
        for index,role in enumerate(('child','pending','correction')):
            cid=ids[role];gid=ids['guardian'];rid=cid+'-review';cases[role]=rid
            repo.execute('INSERT INTO guardian_links VALUES(?,?,?,?,?,?)',(cid,gid,'Aluno fictício '+role,1,'active',now-86400))
            repo.execute('INSERT INTO review_consents VALUES(?,?,?,?,?)',(cid,gid,1,VERSION,now-86400))
            repo.execute('INSERT INTO review_consent_events VALUES(?,?,?,?,?,?)',(token(),cid,gid,1,VERSION,now-86400))
            state={'child':'approved','pending':'pending','correction':'correction'}[role]
            repo.execute('INSERT INTO enrollment_reviews VALUES(?,?,?,?,?,?,?,?,?)',(rid,cid,gid,VERSION,state,reason,now,now,None))
            repo.execute('INSERT INTO review_events VALUES(?,?,?,?,?,?)',(token(),rid,None,'qa.fixture.'+state,reason,now))
            if role=='pending':
                repo.execute('INSERT INTO review_photos VALUES(?,?,?)',(rid,vault.encrypt(picture('REVIEW TEST / NOT A FACE',2)),now+48*3600))
        repo.execute('INSERT INTO account_status VALUES(?,?,?,?)',(ids['suspended'],'suspended','QA: suspensão reversível para teste',now))
        # Mutual contact acceptance plus guardian consent for every minor pair.
        pairs=[('child','guardian'),('child','tutor'),('guardian','tutor'),('child','admin')]
        for index,(a,b) in enumerate(pairs):
            left,right=ids[a],ids[b];req=BATCH+'-contact-'+str(index)
            repo.execute('INSERT INTO contact_requests VALUES(?,?,?,?,?,?,?)',(req,left,right,1,'approved',now-86400,now+86400))
            for x,y in ((left,right),(right,left)):repo.execute('INSERT INTO contacts VALUES(?,?,1)',(x,y))
            if a=='child':repo.execute('INSERT INTO contact_consents VALUES(?,?,?,1)',(req,left,ids['guardian']))
        # One pending tutor contact for accepting/declining without disturbing chat.
        repo.execute('INSERT INTO contact_requests VALUES(?,?,?,?,?,?,?)',(BATCH+'-contact-pending',ids['guardian'],ids['admin'],0,'pending',now,now+86400))
        link=BATCH+'-school';cid=ids['child']
        repo.execute('INSERT INTO tutor_links VALUES(?,?,?,?,?,?,?,?,?,?)',(link,cid,ids['guardian'],ids['tutor'],'history','active','school-v1',now-7*86400,now+86400,now-7*86400))
        repo.execute('INSERT INTO school_privacy VALUES(?,?,?)',(cid,'shared',now-7*86400))
        repo.execute('INSERT INTO school_audit VALUES(?,?,?,?,?)',(token(),cid,ids['guardian'],'qa.synthetic.timeline',now))
        posts=[]
        captions=['Meu projeto de leitura ganhou um desenho novo.','Descobri como dobrar uma ponte de papel.','Hoje o grupo resolveu um desafio em conjunto.','Uma pausa para compartilhar uma ideia criativa.']
        for index,role in enumerate(('child','guardian','tutor')):
            uid=ids[role]
            for j,caption in enumerate(captions):
                pid=f'{BATCH}-post-{role}-{j}';mid=uid+'-photo-'+str(j)
                if j%2:repo.execute('INSERT INTO media VALUES(?,?,?,?)',(mid,uid,'image/jpeg',picture(role+' '+str(j),index+j)))
                repo.execute('INSERT INTO posts VALUES(?,?,?,?,0,?,NULL)',(pid,uid,caption+' [DEMO '+role+']',mid if j%2 else None,now-3*86400-(j+1)*3600))
                if j%2:repo.execute('INSERT INTO post_media VALUES(?,?,0)',(pid,mid))
                if j==3:repo.execute('INSERT INTO post_media VALUES(?,?,1)',(pid,uid+'-avatar'))
                repo.execute('INSERT INTO post_categories VALUES(?,?)',(pid,['education','art','sports','music'][j]))
                repo.execute('INSERT INTO likes VALUES(?,?)',(ids['admin'],pid))
                repo.execute('INSERT INTO comments VALUES(?,?,?,?,?)',(pid+'-comment',ids['admin'],pid,'DEMO: gostei de acompanhar o processo!',now-120))
                posts.append(pid)
        for j in range(3):
            pid=f'{BATCH}-recorte-{j}'
            repo.execute('INSERT INTO posts VALUES(?,?,?,?,1,?,?)',(pid,cid,'Recorte fictício: descoberta '+str(j+1),cid+'-avatar',now-j*1800,now+86400-j*1800))
            repo.execute('INSERT INTO post_categories VALUES(?,?)',(pid,'education'))
        repo.execute('INSERT INTO posts VALUES(?,?,?,?,1,?,?)',(BATCH+'-expired',cid,'Recorte expirado de QA',None,now-90000,now-3600))
        dialogue=['Vamos preparar a atividade de amanhã?','Sim! Separei papel e lápis.','Qual parte você quer começar?','Quero desenhar a primeira ideia.','Podemos comparar duas soluções.','Boa! Vou anotar as diferenças.','Se precisar, peça uma pausa.','Tudo bem, estou organizando o material.','Depois compartilhamos o resultado.','Combinado! Posso mostrar meu desenho?','Claro, quando estiver pronto.','Obrigado por ajudar no projeto!']
        for k,role in enumerate(('guardian','tutor','admin')):
            for j,line in enumerate(dialogue):
                a,b=(cid,ids[role]) if j%2==0 else (ids[role],cid)
                repo.execute('INSERT INTO messages VALUES(?,?,?,?,?,?)',(f'{BATCH}-pv-{k}-{j}',a,b,line,now-7200+k*600+j*45,int(j<10)))
        for j in range(24):
            pid=posts[j%len(posts)];seen=now-(j+1)*3600;key=f'conexia-classroom-qa-v1-activity-e2e-{j}'
            repo.execute('INSERT INTO feed_views VALUES(?,?,?,?,?,?,?,?)',(key,cid,pid,pid+'-'+str(j),'education' if j%2 else 'art',time.strftime('%Y-%m-%d',time.gmtime(seen)),seen,seen+4))
        for j,pid in enumerate((posts[4],posts[8])):
            rid=f'{BATCH}-report-{j}'
            repo.execute('INSERT INTO reports VALUES(?,?,?,?,?,?)',(rid,cid,pid,'QA: conteúdo sinalizado para exercício de moderação.',now-j*300,'pending'))
            repo.execute('INSERT INTO report_context VALUES(?,?,?,?,?)',(rid,'other',1,'post','DEMO: evidência fictícia para testar remover/arquivar.'))
        repo.execute('INSERT INTO blocks VALUES(?,?)',(cid,ids['suspended']))
        repo.execute('INSERT INTO family_discussions VALUES(?,?,?,?,?,?,?)',(BATCH+'-discussion',cid,ids['guardian'],posts[4],ids['guardian'],'open',now))
        manifest=dict(namespace=BATCH,notice=reason,ids=ids,cases=cases,posts=posts,
                      counts=dict(accounts=8,posts=12,activeRecortes=3,expiredRecortes=1,messages=36,pendingReports=2,feedViews=24),
                      coverage={'admin':['summary','users','reports','enrollments'],'child':['posts','stories','messages','comments','likes','media','notifications','school'],
                                'guardian':['children','consent','activity','contacts','school'],
                                'restrictions':['pending review','correction','unverified email','suspension'],
                                'manual':['camera hardware','Dark Mode','keyboard','cloud networking','load testing']})
        repo.execute('INSERT INTO seed_runs VALUES(?,?,?)',(BATCH,now,json.dumps(manifest)))
        assert not repo.rows('PRAGMA foreign_key_check')
    return manifest


def main():
    if os.environ.get('CONEXIA_DEV')!='1' or os.environ.get('FIREBASE_PROJECT_ID')!='conexiabeta2' or os.environ.get('FIREBASE_AUTH_EMULATOR_HOST'):
        raise SystemExit('Exclusivo do Firebase de QA conexiabeta2; não execute em produção.')
    password=os.environ.get('QA_PASSWORD','')
    if len(password)<12:raise SystemExit('Defina QA_PASSWORD com pelo menos 12 caracteres.')
    root=Path(__file__).resolve().parent
    db=Path(os.environ.get('DATABASE_PATH',str(root/'conexia.sqlite3')))
    if not db.is_file():raise SystemExit('Banco existente não encontrado.')
    check=sqlite3.connect(db)
    try:
        count=check.execute("SELECT count(*) FROM firebase_identities WHERE uid GLOB 'conexia-manual15-v1-[0-9][0-9]'").fetchone()[0]
        if count!=15:raise SystemExit('Prepare primeiro as 15 contas com create_manual_test_accounts.py.')
        for role,*_ in SPECS:
            uid=BATCH+'-'+role;mail=role+'.e2e.demo@example.com'
            row=check.execute('SELECT id FROM users WHERE email=? OR id=?',(mail,uid)).fetchone()
            if row and row[0]!=uid:raise SystemExit('Conflito de conta local; nenhuma identidade remota foi criada.')
    finally:check.close()
    output=Path.home()/'Downloads/Conexia-acessos-demo-e2e.json'
    accounts=[dict(uid=BATCH+'-'+role,role=label,name=name,email=role+'.e2e.demo@example.com',password=password,isDemo=True)
              for role,label,name,birth,scenario in SPECS]
    import firebase_admin
    from firebase_admin import auth
    app=firebase_admin.initialize_app(options={'projectId':'conexiabeta2'},name=BATCH)
    key=re.search(r"apiKey: '([^']+)'",(root.parent/'lib/firebase_options.dart').read_text(encoding='utf-8')).group(1)
    def login(a):
        req=urllib.request.Request('https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key='+key,
            data=json.dumps(dict(email=a['email'],password=password,returnSecureToken=True)).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=30) as response:
            result=json.load(response)
            assert result['localId']==a['uid']
            return result['idToken']
    existing=set()
    for a in accounts:
        for lookup,value in ((auth.get_user,a['uid']),(auth.get_user_by_email,a['email'])):
            try:u=lookup(value,app=app)
            except auth.UserNotFoundError:continue
            if u.uid!=a['uid'] or u.email!=a['email'] or (u.custom_claims or {}).get('qa_fixture')!=BATCH:
                raise SystemExit('Conflito Firebase; nenhuma conta será substituída.')
            existing.add(a['uid'])
        if a['uid'] in existing:login(a)
    backup=Path.home()/'Documents/Conexia-backups'/f'demo-e2e-{time.time_ns()}.sqlite3';backup.parent.mkdir(parents=True,exist_ok=True)
    source=sqlite3.connect(db);target=sqlite3.connect(backup)
    try:source.backup(target)
    finally:source.close();target.close()
    keyfile=Path(os.environ.get('CONEXIA_REVIEW_KEY_FILE',str(Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local/share')))/'Conexia/review.key')))
    vault=ReviewVault(keyfile.read_bytes().strip())
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(dict(namespace=BATCH,accounts=accounts,notice='Credenciais fictícias de QA; não publicar no Git.'),ensure_ascii=False,indent=2),encoding='utf-8')
    tokens={}
    for a in accounts:
        if a['uid'] not in existing:
            auth.create_user(uid=a['uid'],email=a['email'],password=password,display_name=a['name'],email_verified=not a['uid'].endswith('-unverified'),app=app)
            auth.set_custom_user_claims(a['uid'],{'qa_fixture':BATCH},app=app)
        tokens[a['uid']]=login(a)
    repo=Repository(str(db))
    try:
        result=seed(repo,vault)
        from service import Service
        from firebase_identity import FirebaseIdentity
        from security import ApiError
        service=Service(repo,firebase=FirebaseIdentity('conexiabeta2'),administration=True,review_required=True,review_vault=vault)
        service.allow_demo=True
        def call(path,role):return service.dispatch('GET',path,{},tokens[BATCH+'-'+role],ip=role)
        for role,*_ in SPECS:
            assert call('/me',role)['isDemo']
        assert call('/admin/summary','admin')['familyLinks']>=3
        assert call('/admin/reports','admin')['items']
        assert call('/posts','child')['items']
        assert call('/stories','child')['items']
        assert len(call('/conversations','child')['items'])>=3
        assert call('/guardian/children','guardian')['items']
        assert call('/school/students','tutor')['items']
        for role in ('pending','correction','unverified','suspended'):
            try:call('/posts',role)
            except ApiError as error:assert error.status==403
            else:raise AssertionError('Restrição esperada: '+role)
        result['firebaseValidated']=True
        output.write_text(json.dumps(dict(namespace=BATCH,accounts=accounts,manifest=result),ensure_ascii=False,indent=2),encoding='utf-8')
        print('Cenário integrado preparado. Contas:',len(accounts),'| Acessos fora do Git:',output)
        print(json.dumps(result['counts']))
    finally:repo.db.close()


if __name__=='__main__':main()
