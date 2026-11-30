"""Send existing private credentials through stdin, never command arguments/logs."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--project',required=True)
    p.add_argument('--service',required=True)
    p.add_argument('--environment',required=True)
    p.add_argument('--apply',action='store_true')
    args=p.parse_args()
    railway=shutil.which('railway')
    if not railway:raise SystemExit('Railway CLI não encontrada.')
    def run(command,value=None):
        result=subprocess.run([railway,*command],input=value,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if result.returncode:raise RuntimeError('Railway recusou a operação; nenhum conteúdo privado será impresso.')
        return result.stdout
    status=json.loads(run(['status','--json']))
    if status['id']!=args.project:raise SystemExit('Projeto vinculado diferente do destino autorizado.')
    common=['--project',args.project,'--service',args.service,'--environment',args.environment]
    existing=json.loads(run(['variable','list',*common,'--json']))
    if existing.get('CONEXIA_ENV')!='demo' or existing.get('CONEXIA_MEDIA_STORAGE')!='sqlite':
        raise SystemExit('Esta preparação é exclusiva do ambiente demo/SQLite.')
    credential=Path.home()/'Downloads/conexiabeta2-firebase-adminsdk-fbsvc-38fbe3275a.json'
    key=Path.home()/'AppData/Local/Conexia/review.key'
    raw=credential.read_text(encoding='utf-8')
    if json.loads(raw)['project_id']!=existing['FIREBASE_PROJECT_ID']:raise SystemExit('Projeto Firebase incompatível.')
    from cryptography.fernet import Fernet
    secret=key.read_text(encoding='utf-8').strip();Fernet(secret.encode())
    values={'FIREBASE_ADMIN_JSON':raw,'CONEXIA_REVIEW_KEY':secret,'CONEXIA_MAINTENANCE':'1','RAILWAY_RUN_UID':'0'}
    for name,value in values.items():
        if name in ('FIREBASE_ADMIN_JSON','CONEXIA_REVIEW_KEY') and existing.get(name) and existing[name]!=value:
            raise SystemExit('Segredo existente diferente; rotação automática recusada: '+name)
    if not args.apply:
        print('Destino e arquivos conferidos. Use --apply para enviar quatro variáveis sem iniciar deploy.')
    else:
        for name,value in values.items():
            run(['variable','set',name,'--stdin','--skip-deploys',*common],value)
            print('Configurada:',name)
        print('Segredos configurados sem exibir conteúdo. Nenhum deploy disparado por este script.')
