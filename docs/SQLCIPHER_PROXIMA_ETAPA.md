# SQLCipher: próxima etapa de proteção integral do arquivo

Este roteiro prepara uma mudança futura. O driver de produção continua sendo
`sqlite3`; SQLCipher NÃO foi habilitado no banco publicado. AES-GCM por campo e
Fernet permanecem necessários mesmo com a futura criptografia de páginas.
O APK/Web não recebem a chave do banco: o SQLite está no back-end do Railway.

## 1. Instalar e verificar em ambiente separado

O binding `sqlcipher3` oferece wheels estáticas. A versão consultada nesta etapa é
0.6.5; homologar a versão e a versão SQLCipher embutida antes de fixá-las no build.
Usar instalação binária explícita para falhar claramente se não houver wheel para
o Python/arquitetura, em vez de compilar silenciosamente com outro SQLite.

PowerShell, na raiz do projeto:

```powershell
py -m venv "$env:LOCALAPPDATA\Conexia\sqlcipher-lab"
& "$env:LOCALAPPDATA\Conexia\sqlcipher-lab\Scripts\python.exe" -m pip install --only-binary=:all: sqlcipher3==0.6.5
& "$env:LOCALAPPDATA\Conexia\sqlcipher-lab\Scripts\python.exe" -c "from sqlcipher3 import dbapi2 as db; c=db.connect(':memory:'); print(c.execute('PRAGMA cipher_version').fetchone()); c.close()"
```

No container Linux de homologação, com Python 3.13 (como o Dockerfile atual):

```bash
python -m venv /tmp/conexia-sqlcipher-lab
/tmp/conexia-sqlcipher-lab/bin/python -m pip install --only-binary=:all: sqlcipher3==0.6.5
/tmp/conexia-sqlcipher-lab/bin/python -c "from sqlcipher3 import dbapi2 as db; c=db.connect(':memory:'); print(c.execute('PRAGMA cipher_version').fetchone()); c.close()"
```

`PRAGMA cipher_version` deve retornar uma versão não vazia. O SQLite padrão ignora
PRAGMAs desconhecidos: executar `PRAGMA key` sem essa checagem não prova proteção.
Não substituir bibliotecas SQLite do sistema operacional para instalar este binding.

## 2. Chave exclusiva fora do Git e do banco

Criar chave aleatória de 32 bytes, diferente de AES de mensagens/PII e de Fernet.
Guardar no gerenciador de segredos do serviço como `CONEXIA_SQLCIPHER_KEY_HEX`.
Não digitá-la como argumento de terminal, colocar no Dockerfile ou imprimir em logs.
Para laboratório, criar arquivo privado NOVO, com ACL restrita no Windows:

```powershell
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\Conexia" | Out-Null
@'
import os, secrets
from pathlib import Path
path = Path(os.environ['LOCALAPPDATA']) / 'Conexia' / 'sqlcipher-key.env'
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w', encoding='utf-8') as f:
    f.write('CONEXIA_SQLCIPHER_KEY_HEX=' + secrets.token_hex(32) + '\n')
print('Arquivo privado criado; restringir ACL e guardar recuperação protegida.')
'@ | & "$env:LOCALAPPDATA\Conexia\sqlcipher-lab\Scripts\python.exe" -
```

No Windows, restringir ACL à conta operadora pelo gerenciamento de segurança do
arquivo; o modo 0600 de `os.open` não implementa uma ACL privada completa.
O processo futuro pode carregar o arquivo privado com python-dotenv. No Railway,
usar variáveis secretas. Guardar uma cópia de recuperação criptografada separada.

## 3. Adaptar TODAS as conexões antes de trocar o arquivo

Criar uma fábrica compartilhada de conexões. Ela deve importar `sqlcipher3.dbapi2`,
validar a chave hexadecimal, definir a chave ANTES da primeira consulta ao schema,
confirmar `cipher_version`, testar `sqlite_master` e aplicar os PRAGMAs atuais.
Exemplo do núcleo da futura fábrica (não habilitado no código atual):

```python
import os, re
from sqlcipher3 import dbapi2 as db

def open_encrypted(path):
    key = os.environ.get('CONEXIA_SQLCIPHER_KEY_HEX', '')
    if not re.fullmatch(r'[0-9a-fA-F]{64}', key):
        raise RuntimeError('Chave SQLCipher ausente/inválida')
    connection = db.connect(path, check_same_thread=False, timeout=5)
    try:
        if not connection.execute('PRAGMA cipher_version').fetchone():
            raise RuntimeError('Driver sem SQLCipher')
        # Interpolação permitida somente depois da validação hexadecimal estrita.
        connection.execute(f"PRAGMA key = \"x'{key}'\"")
        connection.execute('SELECT count(*) FROM sqlite_master').fetchone()
        connection.row_factory = db.Row
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('PRAGMA busy_timeout=5000')
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('PRAGMA synchronous=FULL')
        return connection
    except BaseException:
        connection.close()
        raise
```

Pontos encontrados no Conexia que exigem adaptação:

- `repository.py`: conexão, Row, transações e funções SQLite de criptografia.
- `data_crypto.py`: tratar `IntegrityError` do MESMO driver, mantendo o ledger de nonces.
- `service.py`, `server.py`, `production.py`: alinhar classes de exceção; o banco de
  rate limits (`.limits.sqlite3`) também precisa de política/chave própria ou proteção
  explícita. Não deixar o segundo arquivo legível por esquecimento.
- `backup.py`, `cloud_data.py`, `migrate_data_crypto.py`, `migrate_media_storage.py`:
  abrir origens/destinos com o driver e as chaves corretas; backup deve permanecer
  criptografado. O helper atual de backup usa SQLite padrão e NÃO pode ser usado
  depois da conversão sem essa adaptação.
- Seeds e scripts administrativos que usam `sqlite3.connect` diretamente: migrar
  para a fábrica ou bloquear execução sobre bancos SQLCipher.

Inventário atualizado por comando:

```powershell
rg -n 'sqlite3.connect|import sqlite3|from sqlite3' backend scripts -g '*.py'
```

Instalar o pacote ou mudar somente o import de `repository.py` não conclui essa etapa.

## 4. Converter uma cópia offline com sqlcipher_export

Parar API/workers, criar backup consistente (incluindo WAL), validar integridade e
trabalhar primeiro numa cópia. Não abrir o arquivo existente com uma chave esperando
que ele se converta automaticamente. O fluxo explícito cria outro arquivo usando
`ATTACH ... KEY` e `sqlcipher_export()`, preservando as camadas AES/Fernet existentes.

Núcleo do futuro comando de migração, com variáveis carregadas de configuração
privada. Executar primeiro em cópia de homologação; o exemplo não troca o banco ativo:

```python
import os, re
from pathlib import Path
from sqlcipher3 import dbapi2 as db

source = Path(os.environ['SQLCIPHER_SOURCE_COPY']).resolve()
target = Path(os.environ['SQLCIPHER_NEW_TARGET']).resolve()
key = os.environ.get('CONEXIA_SQLCIPHER_KEY_HEX', '')
if not source.is_file() or source == target or not re.fullmatch(r'[0-9a-fA-F]{64}', key):
    raise RuntimeError('Origem/destino/chave inválidos')
# Criação exclusiva: não sobrescrever banco nem backup.
fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
os.close(fd)
connection = db.connect(str(source))  # Cópia SQLite existente: sem PRAGMA key.
try:
    if not connection.execute('PRAGMA cipher_version').fetchone():
        raise RuntimeError('SQLCipher obrigatório')
    schema_version = int(connection.execute('PRAGMA user_version').fetchone()[0])
    connection.execute(f"ATTACH DATABASE ? AS encrypted KEY \"x'{key}'\"", (str(target),))
    connection.execute("SELECT sqlcipher_export('encrypted')").fetchone()
    connection.execute(f'PRAGMA encrypted.user_version={schema_version}')
    connection.commit()
    connection.execute('DETACH DATABASE encrypted')
finally:
    connection.close()

check = db.connect(str(target))
try:
    check.execute(f"PRAGMA key = \"x'{key}'\"")
    if check.execute('PRAGMA cipher_integrity_check').fetchall():
        raise RuntimeError('HMAC/páginas inválidos')
    if check.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise RuntimeError('Integridade SQLite inválida')
    if check.execute('PRAGMA foreign_key_check').fetchall():
        raise RuntimeError('Referências inválidas')
finally:
    check.close()
print('Cópia exportada e validada; banco ativo permanece inalterado.')
```

Comparar schema, triggers, índices, `user_version`, contagens e conteúdo lógico de
TODAS as tabelas, incluindo `crypto_nonces`, `crypto_versions`, fotos e sessões.
Depois testar leitura sem chave e com chave errada (devem falhar ao consultar
`sqlite_master`) e com chave certa (deve passar), além da suíte funcional.
`cipher_integrity_check` sem linhas indica ausência de erros; `integrity_check`
deve retornar `ok`. Manter backup protegido; não prometer apagamento forense de
snapshots/SSD ao remover a antiga cópia SQLite.

## 5. Build, homologação e corte no Railway

Após implementar e testar a fábrica/migração, acrescentar a dependência homologada
ao requirements e instalar no Dockerfile atual. Validar imagem Linux em CI; não
presumir que a wheel testada no Windows comprova funcionamento no container.

```powershell
docker build -t conexia-sqlcipher:qa .
docker run --rm --entrypoint python conexia-sqlcipher:qa -c "from sqlcipher3 import dbapi2 as db; c=db.connect(':memory:'); print(c.execute('PRAGMA cipher_version').fetchone()); c.close()"
```

Executar a matriz de testes com o driver SQLCipher, incluindo migração AES/rotação,
restauração de backup, conexões após restart, duas instâncias de conexão, WAL,
backup durante atividade, falha sem chave e falha com chave errada. A demonstração
AES atual mede a camada de campos; repetir o benchmark com a camada de páginas.

Somente depois: janela de manutenção, versão nova do back-end, chave privada,
exportação do banco real para NOVO arquivo no volume, validação completa, alteração
do `DATABASE_PATH` e smoke tests. Em erro, manter manutenção e reverter versão,
caminho e chaves correspondentes; não iniciar gravando em dois bancos divergentes.
Não trocar banco aberto com WAL ativo nem apagar o volume.

## Verificação realizada nesta entrega

O exemplo de exportação acima foi executado em uma cópia temporária no Windows,
com Python 3.14, binding `sqlcipher3==0.6.5` instalado em diretório isolado e
SQLCipher `4.20.0 community`. As 51 tabelas do schema de teste preservaram contagens
e definições de schema; uma mensagem já protegida por AES-GCM continuou legível
com as chaves de campo corretas após a exportação. Consultas com chave de arquivo
ausente, incorreta ou com SQLite padrão foram rejeitadas. As duas verificações de
integridade passaram. Nada foi instalado no ambiente Python de produção nem
convertido no banco real. Isso não substitui homologação do container Linux e a
refatoração de todas as conexões listadas acima.

## Referências oficiais consultadas

- [Binding Python e instalação](https://github.com/coleifer/sqlcipher3)
- [Distribuição sqlcipher3](https://pypi.org/project/sqlcipher3/)
- [Exportação SQLite para SQLCipher](https://www.zetetic.net/sqlcipher/encrypting-plaintext-databases/)
- [PRAGMAs e verificações de integridade](https://www.zetetic.net/sqlcipher/sqlcipher-api/)
