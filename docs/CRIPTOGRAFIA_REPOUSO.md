# Criptografia de campos no Conexia

Implementação AES-256-GCM usando `cryptography`, além do Fernet já utilizado nas
capturas. Não é criptografia de ponta a ponta nem criptografia integral do SQLite.
Um processo comprometido que tenha as chaves ainda consegue ler os dados.

## Escopo e formato

- `messages.text`: conteúdo privado; AAD vincula ID, remetente, destinatário e data.
- `users.birth`: nascimento exato; AAD vincula o ID do usuário.
- `guardian_links.child_name`: nome civil do menor, separado do apelido pesquisável.
- `report_context.evidence`: cópia de mensagem denunciada, vinculada à denúncia.
- E-mail, apelido/nome público, IDs e metadados de relacionamentos continuam legíveis.
  Fotos de perfil, posts e demais campos não estão cobertos por esta implementação.

Cada campo protegido contém envelope `cxg1:` com `key_version`, nonce de 96 bits,
ciphertext e tag de 128 bits. Chaves independentes de 256 bits para `messages` e
`pii`. O prefixo/formato não é uma chave. O AAD é autenticado, não secreto.

O nonce vem de `secrets.token_bytes(12)`. `crypto_nonces` impede duplicação do par
fingerprint da chave/nonce no mesmo banco, mesmo com aliases de versão diferentes.
O registro faz parte da transação. Não apagar o histórico de nonces. Bancos clonados
para outros ambientes devem receber chaves próprias; depois de restaurar um backup
antigo, fazer rotação para chaves novas antes de aceitar gravações. A unicidade não
deve ser presumida entre cópias independentes do banco usando as mesmas chaves.

Os endpoints criptografam os valores antes do INSERT. Triggers são proteção adicional
para scripts legados com acesso ao banco pelo Repository. Leituras de mensagens e
exportações só descriptografam depois da autorização; denúncias exigem participação
na conversa e a leitura da evidência exige administração autorizada. Falhas de tag ou
contexto não retornam texto parcial. Rotinas internas com chaves, como migração e
cálculos de idade, pertencem ao perímetro confiável do servidor.

## Chaves e ativação

Variáveis privadas: `CONEXIA_DATA_ENCRYPTION=required` e `CONEXIA_DATA_KEYS`.
A segunda contém JSON neste formato (substituir por segredos reais, nunca commitar):

```json
{"active":{"messages":"v1","pii":"v1"},"keys":{"messages":{"v1":"BASE64_DE_32_BYTES"},"pii":{"v1":"OUTRA_CHAVE_BASE64_DE_32_BYTES"}}}
```

Gerador escreve exclusivamente em arquivo novo fora do repositório e não imprime
segredos. Exemplo no PowerShell, usando uma pasta privada já criada:

```powershell
.\backend\.venv-vision\Scripts\python.exe backend/generate_data_keys.py --output "$env:LOCALAPPDATA\Conexia\data-keys.env"
```

Restringir ACL desse arquivo à conta do operador (chmod 0600 não basta no Windows),
guardar cópia de recuperação protegida e carregar as variáveis no ambiente privado
do serviço. Não enviar o arquivo por chat, Git, frontend ou APK. Em produção, usar as
variáveis secretas do Railway. Não reutilizar a chave Fernet. A versão não pode apontar
para outra chave: `crypto_versions` registra apenas fingerprints e rejeita substituição.

Sem configuração, bancos antigos permanecem no modo legado para permitir preparação
da migração sem derrubar o serviço. Com `required`, chave ausente/ inválida interrompe
a inicialização. Um banco marcado como protegido recusa abertura sem as chaves, mesmo
se a variável de ativação for removida. Dados legados não migrados impedem o runtime
criptografado de iniciar; nunca há fallback automático para gravar mensagens legíveis.

## Migração e rotação offline

1. Parar a API e os workers; no Railway, colocar a API em manutenção e aguardar o
   encerramento do processo anterior. Um sinalizador local sozinho não para a API.
2. Conferir a cópia de segurança e a configuração de todas as versões necessárias.
3. Rodar dry-run (somente leitura, verifica chaves, tags e contextos):

```powershell
.\backend\.venv-vision\Scripts\python.exe backend/migrate_data_crypto.py --database CAMINHO_DO_BANCO --env-file CAMINHO_PRIVADO_DO_ENV
```

4. Aplicar explicitamente, com um caminho NOVO para o backup fora do Git:

```powershell
$env:CONEXIA_MAINTENANCE="1"
.\backend\.venv-vision\Scripts\python.exe backend/migrate_data_crypto.py --database CAMINHO_DO_BANCO --backup CAMINHO_PRIVADO_DO_BACKUP --env-file CAMINHO_PRIVADO_DO_ENV --apply
```

O backup consistente inclui WAL. Ele contém o estado anterior, inclusive dados em
claro numa primeira migração: guardar em armazenamento criptografado com acesso
restrito e política de retenção. Não tratar esse backup como arquivo público.
A migração revalida todos os registros e atualiza os campos numa transação, verifica
integridade/FKs e faz checkpoint/TRUNCATE e VACUUM para remover páginas antigas da
cópia de trabalho. Isso não apaga backups, snapshots do provedor nem garante apagamento
forense em SSD. Falha exige manter manutenção, corrigir a causa ou restaurar backup
e chaves correspondentes; nunca remover a proteção para iniciar em texto claro.

Para rotacionar, criar `v2` com NOVAS chaves em cada finalidade, manter `v1` no JSON
e mudar `active` para `v2`. Executar o MESMO script com novo backup. Registros em
`v1` são recriptografados com novo nonce e tag, e os já em `v2` são preservados.
Somente retirar chaves antigas após confirmar migração completa e considerar a
retenção de backups. Não trocar o material de `v1` mantendo seu identificador.
O gerador também prepara a próxima versão sem sobrescrever o arquivo anterior:

```powershell
.\backend\.venv-vision\Scripts\python.exe backend/generate_data_keys.py --rotate-from CAMINHO_PRIVADO_DO_ENV_ANTERIOR --output CAMINHO_PRIVADO_DO_NOVO_ENV
```

Antes de sair da manutenção, iniciar com o JSON completo e validar login, idade,
vínculos, envio/leitura, exportação e moderação com contas autorizadas.

## Evidências e estado da entrega

`test_data_crypto.py` cobre sigilo, nonce/tag, adulteração, troca entre registros,
colisões de nonce, migração, rotação, recuperação, chave incorreta, ausência de chaves,
autorização antes de descriptografar, exportação e preservação das regras familiares.
Testes usam bancos temporários; não executam migração no banco publicado.

Implementação preparada e testada localmente. A configuração de chaves e a migração
do SQLite real no Railway NÃO foram executadas nesta etapa. Não apresentar o ambiente
publicado como já criptografado com AES até concluir a ativação operacional.

Referências: https://cryptography.io/en/latest/hazmat/primitives/aead/ e
https://cheatsheetseries.owasp.org/cheatsheets/Cryptographic_Storage_Cheat_Sheet.html
