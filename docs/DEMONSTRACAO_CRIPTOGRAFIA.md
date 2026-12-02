# Demonstração auditável para a banca

## Executar no Windows / PowerShell

Na pasta do projeto:

```powershell
cd C:\Users\Pc\Downloads\teste\teste_app
.\backend\.venv-vision\Scripts\python.exe backend/demo_crypto_audit.py --output "$env:USERPROFILE\Downloads\Conexia-auditoria-criptografia.json"
```

Se não tiver esse ambiente Python, criar um ambiente isolado e instalar as dependências:

```powershell
py -m venv .venv-qa
.\.venv-qa\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv-qa\Scripts\python.exe backend/demo_crypto_audit.py --output "$env:USERPROFILE\Downloads\Conexia-auditoria-criptografia.json"
```

O JSON deve ser um arquivo NOVO. Para repetir, escolher outro nome. O programa não
sobrescreve evidências. Retorna código 0 quando todos os cenários passam e 1 em falha.
Não aceita caminho para banco real, não lê `.env`, não acessa Firebase nem Railway e
ignora configurações AES herdadas apenas dentro do próprio processo de laboratório.
Os bancos e as chaves efêmeras são descartados ao terminar. Tokens e chaves não são
impressos nem exportados; somente mensagens fictícias, ciphertext e medições.

## O que apresentar

| Cenário | Evidência e condição de aprovação |
| --- | --- |
| 1. Persistência | POST HTTP grava a mensagem. Outra conexão SQLite lê o valor confirmado: `cxg1:`, ciphertext, nonce de 12 bytes, tag de 16 bytes e versão v1; sem texto original no campo. |
| 2. Acesso | HTTP 401 sem sessão; 403 para terceiro autenticado; contador de descriptografias igual a zero nesses pedidos. Participante autorizado recebe HTTP 200 e a mensagem original. |
| 3. Integridade | XOR de um bit altera exatamente um byte do ciphertext persistido; leitura direta produz `CryptoError` e API retorna HTTP 503 sem conteúdo parcial. O registro é restaurado depois. |
| 4. Chave errada | Chave AES de mensagens é substituída por outra chave aleatória em memória; leitura direta falha e API responde HTTP 503. A chave PII é mantida para a autorização ocorrer normalmente. |
| 5. Rotação | Servidor fecha; script real de migração recriptografa v1 para v2 com backup; API reabre; sessão anterior lê a mensagem antiga e uma mensagem nova criada em v2. |
| 6. Performance | Banco em arquivo com e sem AES; média, mediana, p95, diferença em ms e percentual, mais todas as amostras no JSON. |

As respostas públicas de falha são genéricas de propósito. A demonstração identifica
no terminal a causa induzida (adulteração ou chave incorreta), sem transformar o
endpoint em um mecanismo que revele detalhes internos do erro criptográfico.

A autenticação do laboratório usa sessões reais do modo de desenvolvimento e as
rotas reais do serviço, pelo `Handler` HTTP do Conexia em `127.0.0.1` numa porta
efêmera. Não é teste do provedor Firebase, HTTPS/WSS, contas de menores ou nuvem.
As regras familiares e outros fluxos têm testes de regressão separados.

O JSON registra horários UTC, versões de Python/SQLite/cryptography, sistema,
commit Git, indicador de alterações locais e SHA-256 dos arquivos centrais. O hash
do próprio JSON aparece no terminal; conferir com:

```powershell
Get-FileHash "$env:USERPROFILE\Downloads\Conexia-auditoria-criptografia.json" -Algorithm SHA256
```

SHA-256 permite conferir o arquivo contra uma cópia/hash guardado separadamente;
não é assinatura digital nem certificação independente. Uma execução aprovada
comprova os cenários executados nessa versão e ambiente, não ausência de todo bug.

## Benchmark reproduzível

Padrão: 200 operações por rodada, cinco rodadas por modo e vinte aquecimentos por
modo. Mesmos dados, schema, WAL, `synchronous=FULL` e tamanho de página. A ordem
dos modos alterna a cada rodada. Gravação mede transação, AES/envelope, ledger de
nonces, INSERT e commit; leitura mede SELECT e descriptografia. A abertura dos
bancos, geração das chaves e autenticação não entram na medição. Leituras usam
cache aquecido; isso não mede armazenamento frio, rede, latência Firebase ou SLA.
As diferenças podem ser negativas por ruído de disco/cache; não existe limiar
artificial que force um resultado favorável. Repetir em hardware representativo.

```powershell
.\backend\.venv-vision\Scripts\python.exe backend/demo_crypto_audit.py --iterations 1000 --repeats 5 --output "$env:USERPROFILE\Downloads\Conexia-auditoria-1000.json"
```

## Regressão automatizada

```powershell
.\backend\.venv-vision\Scripts\python.exe -m unittest discover -s backend -p test_crypto_audit_demo.py -v
.\backend\.venv-vision\Scripts\python.exe -m unittest discover -s backend -p test_data_crypto.py -v
.\backend\.venv-vision\Scripts\python.exe -m unittest discover -s backend
```

O teste da demonstração executa os seis cenários por subprocesso e verifica o JSON,
os códigos HTTP, a contagem de descriptografias, a rotação, o hash e a recusa de
sobrescrever o relatório. Usa um benchmark curto de dez operações para a regressão.

A próxima camada está descrita em [SQLCIPHER_PROXIMA_ETAPA.md](SQLCIPHER_PROXIMA_ETAPA.md).
