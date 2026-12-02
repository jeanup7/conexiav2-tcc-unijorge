"""Create a new private dotenv file; never overwrite or print key material."""
import argparse
import json
import os
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from data_crypto import b64, DataCrypto

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True)
    parser.add_argument('--rotate-from',help='Existing private dotenv; retain historical versions in a NEW file')
    args=parser.parse_args();path=Path(args.output).resolve()
    if path.is_relative_to(Path(__file__).resolve().parent.parent):raise SystemExit('Use a protected path outside the repository.')
    config={'active':{'messages':'v1','pii':'v1'},'keys':{p:{'v1':b64(AESGCM.generate_key(bit_length=256))} for p in ('messages','pii')}}
    if args.rotate_from:
        from dotenv import dotenv_values
        previous=dotenv_values(args.rotate_from)
        config=json.loads(previous['CONEXIA_DATA_KEYS'])
        DataCrypto(config)
        for purpose,ring in config['keys'].items():
            i=2
            while 'v'+str(i) in ring:i+=1
            version='v'+str(i)
            ring[version]=b64(AESGCM.generate_key(bit_length=256))
            config['active'][purpose]=version
    DataCrypto(config)
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:
        f.write("CONEXIA_DATA_ENCRYPTION=required\nCONEXIA_DATA_KEYS='"+json.dumps(config,separators=(',',':'))+"'\n")
    print('Private configuration created. Restrict file ACLs and store a protected recovery copy.')
