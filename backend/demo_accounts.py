"""Reserved fictional identities; never authorization from editable profile flags."""
import re

BATCH='conexia-e2e-demo-v1'
SPECS=[
 ('admin','Administrador','Rafael Almeida Demo','1988-04-10','Moderação e revisão de cadastro'),
 ('guardian','Responsável','Marina Ribeiro Demo','1990-09-18','Família, consentimentos e supervisão'),
 ('child','Menor ativo','LiaExplora Demo','2013-05-12','Feed, Recortes, PV e acompanhamento'),
 ('pending','Menor pendente','CaioInventa Demo','2014-07-20','Aguardando revisão humana de captura sintética'),
 ('correction','Menor em correção','SofiCria Demo','2015-02-10','Reenvio solicitado pelo administrador'),
 ('unverified','E-mail pendente','Pedro Martins Demo','1998-01-05','E-mail reservado não confirmado'),
 ('suspended','Conta suspensa','Bruna Costa Demo','1997-11-08','Restrições e reativação administrativa'),
 ('tutor','Tutor','André Ramos Demo','1989-03-25','Acompanhamento escolar autorizado'),
]

def demo_identity(uid):
    return bool(re.fullmatch(r'conexia-manual15-v1-(0[1-9]|1[0-5])',uid)) or uid in {BATCH+'-'+s[0] for s in SPECS}

def permitted_claims(claims):
    uid=claims.get('uid','')
    namespace=claims.get('qa_fixture')
    return demo_identity(uid) and namespace==(BATCH if uid.startswith(BATCH+'-') else 'conexia-manual15-v1')

def directory(repo):
    roles={BATCH+'-'+s[0]:(s[1],s[4]) for s in SPECS}
    rows=repo.rows("SELECT f.uid,u.name,u.email FROM users u JOIN firebase_identities f ON f.user=u.id WHERE f.uid LIKE 'conexia-manual15-v1-%' OR f.uid LIKE 'conexia-e2e-demo-v1-%' ORDER BY u.name")
    return [dict(name=r['name'],email=r['email'],isDemo=True,
                 role=roles.get(r['uid'],('Padrão','Publicações e interações'))[0],
                 scenario=roles.get(r['uid'],('Padrão','Publicações e interações'))[1])
            for r in rows if demo_identity(r['uid'])]
