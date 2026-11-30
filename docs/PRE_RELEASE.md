# Pré-lançamento: configuração e bloqueios operacionais

## Inicialização no Railway

O CMD do container usa `backend/runtime.py`. Quando a plataforma monta o volume
como root, configure `RAILWAY_RUN_UID=0`: o inicializador prepara somente os
diretórios/arquivos conhecidos de `/data` e reduz o processo HTTP para UID 10001.
Não use um comando alternativo que pule esse inicializador.

Os segredos podem ser fornecidos por variáveis privadas `FIREBASE_ADMIN_JSON`
(JSON completo da conta de serviço) e `CONEXIA_REVIEW_KEY` (chave Fernet original).
Eles são usados em memória; não devem ser incluídos no frontend, Dockerfile,
histórico do shell ou Git. Arquivos privados montados continuam sendo aceitos.
O inicializador confere a chave contra as capturas existentes antes de servir.

`scripts/configure_railway_private.py` confere o projeto vinculado e envia os
valores por stdin, sem mostrar conteúdos nem colocá-los nos argumentos. O modo
padrão apenas valida; `--apply` envia, sem disparar deploys. O destino demo deve
ser explicitamente informado por UUIDs de projeto, serviço e ambiente.

Para a primeira carga, mantenha `CONEXIA_MAINTENANCE=1`: somente `/health`
responde 200 com `status=maintenance`; as demais rotas retornam 503 e o banco
não fica aberto. Exporte com `backend/cloud_data.py export` para um arquivo
fora do repositório. O exportador preserva a origem, seleciona as 23 identidades
demo e remove sessões, exclusões remotas pendentes e dados de outras contas.

Transfira o snapshot validado para `/data/incoming/`, execute o subcomando
`import` no container e só então remova o modo de manutenção/reimplante.
A importação exige demo/manutenção, verifica integridade e chave das capturas,
recusa destino já existente e registra um hash para impedir repetição destrutiva.
O volume não é incluído no Git nem na imagem Docker.

## Firebase Spark com mídia no Railway

Para a demonstração sem Firebase Storage, use `.env.spark.example` como referência
e configure `CONEXIA_MEDIA_STORAGE=sqlite`. As imagens permanecem como BLOB no
SQLite, servido exclusivamente pelas rotas autenticadas da API. A captura da
revisão permanece criptografada em sua tabela temporária; sua chave continua
obrigatória. Não há diretório público de fotos nem alteração das permissões.

Nesse modo `CONEXIA_MEDIA_BUCKET` não é necessário. A inicialização recusa banco
com referências ou operações de mídia em nuvem pendentes; não converte nem apaga
objetos existentes silenciosamente. O padrão `firebase` continua exigindo bucket.

Monte `/data` com permissão para o usuário do container, mantenha uma instância
e faça backups consistentes do banco, rate limits e chave. O volume não substitui
backup. Antes do deploy, importe a cópia de demonstração e a chave original,
disponibilize a credencial Firebase Admin como arquivo privado e configure a
origem HTTPS real. Criar a variável com o caminho não envia o arquivo ao servidor.
O armazenamento consome espaço do Railway; essa alternativa não elimina o custo
da hospedagem nem altera automaticamente o faturamento do Google.

## Demonstração na nuvem

Use uma implantação e um banco separados com `CONEXIA_ENV=demo` para preservar
as 15 contas fictícias `conexia-manual15-v1-01` até `15`. Elas mantêm senha,
posts e interações já provisionados. `isDemo: true` é calculado no servidor pela
identidade reservada, nunca por um campo editável do perfil. Produção continua
recusando QA; demonstração admite esses 15 UIDs e os oito papéis reservados do
lote `conexia-e2e-demo-v1`. Veja `docs/DEMO_E2E.md` para o seed integrado.
Não copie o banco da demonstração para produção nem use dados de pessoas reais
no ambiente demo. HTTPS e chave persistem; Storage privado é exigido somente
com `CONEXIA_MEDIA_STORAGE=firebase`.

No build de demonstração adicione `"DEMO_ACCESS": "true"` ao JSON público.
`GET /demo/accounts` fornece apenas nome, e-mail reservado e marcação demo,
sem senha/token. O botão de login abre o seletor e preenche o e-mail. O testador
informa a senha de QA fornecida separadamente pelo organizador: o app não embute
uma senha compartilhada nem oferece acesso anônimo ao conteúdo privado.

## Backend de produção

`python backend/production.py` carrega `.env` sem substituir variáveis já
fornecidas pelo ambiente. `.env.example` contém somente nomes e placeholders.
Use Firebase de produção separado, banco vazio sem seeds e volume persistente
local `/data`. A API recusa emulador, modo de desenvolvimento, visão experimental,
origens sem HTTPS, desativação da revisão e ausência de chave. O modo de mídia
`firebase` exige bucket privado; `sqlite` mantém as imagens no banco persistente.
Firebase Admin usa ADC/identidade de workload ou credencial montada em segredo.

Gere a chave Fernet uma vez em ambiente seguro, monte-a no caminho informado e
preserve backup protegido. A entrada de produção nunca gera uma chave temporária.
A mídia exige bucket com prevenção de acesso público; as regras existentes negam
acesso direto do cliente. Não exporte os bancos/contas QA para esse ambiente.

O Dockerfile executa como UID 10001. Monte `/data` com permissão de escrita para
esse usuário e os segredos somente para leitura. Termine HTTPS em um proxy externo,
restrinja a porta interna e sirva o frontend em sua origem HTTPS autorizada.
`TRUSTED_PROXY`, se necessário, aceita somente o IP exato do proxy: não use `*`.
Sem essa configuração, os cabeçalhos encaminhados não são confiados e os limites
por IP podem agrupar usuários atrás do proxy.

Esta arquitetura exige **uma instância / um processo**, disco persistente local
e backups via `backend/backup.py`, incluindo o banco auxiliar `.limits.sqlite3`
e a chave privada da revisão. Não use SQLite sobre disco efêmero, NFS ou múltiplas
réplicas. Para escalar, migre banco e rate limits para serviços compartilhados.
Os limites persistem em banco separado para sobreviver a reinícios e a rollbacks
de requisições recusadas. O worker continua executando expiração e exclusões.

Administração em produção exige papel em `administrators`, conta adulta verificada
e Firebase válido. Nenhum campo do cliente concede esse papel. O operador deve
provisionar o primeiro administrador em ambiente confiável. A configuração não
substitui MFA, auditoria independente, procedimentos de atendimento ou verificação
de identidade/idade e vínculo familiar.

Após cadastrar e confirmar a conta no app, um operador pode executar
`python backend/grant_admin.py --uid UID_FIREBASE` no host seguro com as mesmas
variáveis de produção; `--revoke` remove o papel. O CLI não cria contas/senhas,
recusa QA e registra a ação. Nunca exponha esse comando como endpoint público.

## Flutter web

Copie `config/frontend.example.json` para `config/frontend.json` e preencha com
as opções públicas do Firebase e URL HTTPS real. Execute:

```
python scripts/build_web_release.py config/frontend.json
```

O helper recusa placeholders, URL local e qualquer campo fora da lista pública permitida.
Nunca coloque senhas, chaves Admin ou arquivos privados em `--dart-define`: todo
valor de frontend é público. Configurações Firebase geradas são mantidas somente
como padrão de desenvolvimento; release utiliza os valores de build. Após deploy,
configure domínio autorizado do Firebase Auth, restrições das chaves e teste
confirmação/recuperação de e-mail no domínio real. `.env` não é carregado no Flutter.

## Android

Release não utiliza mais assinatura de debug. Forneça `android/key.properties`
(ignorado pelo Git) com `storeFile`, `storePassword`, `keyAlias`, `keyPassword`
e keystore privado. Use as opções Firebase do app Android no build. Preserve
as configurações nativas do Firebase compatíveis com o applicationId; não altere
o ID sem registrar o novo app. O projeto ainda usa `com.example.teste_app`.

Nesta revisão, a configuração Gradle chegou a compilar o script Kotlin do app,
mas a verificação offline falhou por falta do plugin Kotlin 2.3.0 no cache da
câmera. A tentativa online ficou aguardando dependências e foi interrompida.
Não foi validado APK/AAB assinado. As flags de compatibilidade Kotlin/AGP da
versão Flutter instalada foram preservadas; geram avisos de depreciação.

## Entrega de demonstração — 30/11/2026

O ambiente demo foi implantado no projeto Railway `proactive-peace`, com volume
persistente de 500 MB em `/data`, mídia no SQLite e Firebase Authentication Spark.
API: https://conexiav2-tcc-unijorge-production.up.railway.app
Web: https://conexiabeta2.web.app (Firebase Hosting).

O snapshot importado contém somente as 23 identidades demo. Integridade, chave
das capturas e permissões por papel foram verificadas, com logins Firebase reais
e chamadas HTTPS para feed, Recortes, mídia, PV, notificações, família, tutor,
moderação e revisão. O processo HTTP executa com UID 10001. O modo de manutenção
foi removido depois da carga. Dados e segredos não foram incluídos na imagem/Git.

O APK release foi gerado com a API real e configuração Firebase Android, assinado
por chave própria e verificado pelo apksigner (v2). Cópia entregue em
`~/Downloads/Conexia-demo-1.0.0.apk`. Preserve a chave em
`~/Downloads/Conexia-Android-Assinatura` e o arquivo de acesso privado dessa pasta.
O build mantém avisos de compatibilidade futura Kotlin/AGP, sem impedir a geração.

## Escopo da validação

Suítes automatizadas, análise estática e build web não substituem testes de câmera
em hardware, acessibilidade, carga, restauração real ou publicação em homologação.
O bucket, domínio, volume, credenciais, assinatura e proxy dependem do ambiente
escolhido. Não houve ativação de plano pago/faturamento por esta automação. Railway
continua sujeito aos créditos e limites da conta; é necessário acompanhar o uso.

A compilação anterior com endpoint `.invalid` foi substituída por um novo build
com a API real e `DEMO_ACCESS=true`, publicado no Hosting. Instalação em hardware,
câmera real, restauração operacional e teste de carga continuam pendentes; esta
entrega é um ambiente de demonstração, não certificação para operar com menores
reais. Nenhuma conta de demonstração deve ser usada com dados pessoais reais.
