# Demonstração integrada do Conexia

O cenário preserva os 15 perfis padrão e acrescenta oito contas fictícias.
`isDemo` é derivado da identidade reservada no servidor; não é editável pelo
cliente. O catálogo não entrega senha/token e mostra papel e objetivo de teste.
Contas demo são permitidas no servidor local e em `CONEXIA_ENV=demo`, nunca
na entrada `CONEXIA_ENV=production`. Não use dados reais nesse ambiente.

| Conta / e-mail reservado | Cenário |
|---|---|
| admin.e2e.demo@example.com | Administração, moderação e revisão de cadastros |
| guardian.e2e.demo@example.com | Responsável por três menores, consentimentos, contatos e escola |
| child.e2e.demo@example.com | Menor ativo: feed, Recortes, PV e supervisão |
| pending.e2e.demo@example.com | Revisão pendente com JPEG sintético criptografado |
| correction.e2e.demo@example.com | Cadastro em correção, permite captura e reenvio |
| unverified.e2e.demo@example.com | E-mail reservado sem confirmação; recursos sociais bloqueados |
| suspended.e2e.demo@example.com | Suspensão reversível pela administração |
| tutor.e2e.demo@example.com | Acompanhamento autorizado de categorias e horários do menor ativo |

## Preparação e reexecução

No host confiável do ambiente de demonstração, configure `CONEXIA_DEV=1`,
`FIREBASE_PROJECT_ID=conexiabeta2`, `GOOGLE_APPLICATION_CREDENTIALS`,
`QA_PASSWORD` (mínimo 12 caracteres) e, se necessário, `DATABASE_PATH` e
`CONEXIA_REVIEW_KEY_FILE`. A chave Fernet existente precisa estar disponível.
Execute `python backend/seed_demo_e2e.py`.
O banco deve conter previamente as 15 contas de `create_manual_test_accounts.py`;
seus posts/PVs podem ser preparados pelos seeds manuais já existentes.
Essa variável de desenvolvimento é
somente do processo de provisionamento; o servidor cloud continua com
`CONEXIA_DEV=0`, `CONEXIA_ENV=demo` e os requisitos privados de produção.

O script faz backup SQLite, recusa identidades Firebase conflitantes, não
redefine senhas e salva os acessos fora do Git em
`~/Downloads/Conexia-acessos-demo-e2e.json`. Depois de provisionar, autentica os
oito perfis e verifica recursos/restrições pelo serviço com Firebase real.
O manifesto no `seed_runs` impede duplicações e preserva decisões/interações
feitas pelo testador nas reexecuções. Não execute esse seed contra produção.

No build Flutter configure `DEMO_ACCESS=true`, URL HTTPS e Firebase corretos.
O seletor ordena as contas por papel, preenche o e-mail e mantém a senha sob
controle do testador. Para trocar de papel, saia da sessão antes de selecionar
outra conta. Os perfis padrão mantêm as senhas anteriores; as oito contas novas
usam a senha `QA_PASSWORD` informada pelo operador.

## Roteiro funcional

1. Menor ativo: consulte 12 posts do grupo, três Recortes de 24h, comentários,
   reações e três PVs com 12 mensagens cada. Crie um post, envie nova mídia e
   leia as notificações. Existe um bloqueio reversível para exercitar a lista.
2. Responsável: consulte os três vínculos, autorizações, histórico do feed,
   conversa familiar e acompanhamento escolar do menor ativo.
3. Tutor: consulte o aluno autorizado e os 24 registros simulados, sem acesso
   automático às mensagens privadas. Pausa/revogação continuam funcionando.
4. Administrador: consulte indicadores/contas, duas denúncias pendentes,
   uma captura sintética pendente e o cadastro em correção. Na revisão,
   visualize a captura e teste aprovação, correção ou análise adicional.
   O admin não é responsável pelas crianças, preservando a revisão independente.
5. Após aprovar o menor pendente, atualize sua sessão para verificar a liberação.
   Na conta em correção, teste nova captura e envio. Na conta suspensa, teste
   reativação; na não verificada, confira a restrição por e-mail.
6. Valide temas claro/escuro, texto ampliado, troca de abas, teclado, edição de
   perfil e estados de erro na interface. Esses estados não são dados do banco.

## Limites e rastreabilidade

Todas as identidades, autorizações, aprovações prévias e visualizações são QA.
O JPEG da fila é uma ilustração marcada DEMO/SYNTHETIC, não um rosto nem resultado
biométrico. A fila exercita a **revisão humana existente**, sem alegar reconhecimento
de identidade. Fotos reais não foram coletadas para popular o cenário.

Recortes expiram em 24h e a captura em 48h; manutenção remove dados expirados.
Não prolongamos validade nem restauramos decisões automaticamente para encher
telas. Após consumir os cenários, prepare um banco de demonstração novo a partir
do backup para repeti-los, preservando a chave correspondente. Não restaure
backups sobre usuários reais. Contagens iniciais não são métricas de uso real.

Os testes automatizados cobrem aprovação/descarte da captura, correção/reenvio,
permissões, PV, mídia, posts, notificações e consulta do tutor. Hardware/câmera,
fluxo de e-mail com caixa postal real, acessibilidade com participantes, carga,
falhas de rede na nuvem e serviços externos ainda exigem homologação. E-mails
`example.com` não recebem mensagens; confirmação de QA não comprova entrega.
O app tem notificações internas; o seed não implementa push nem novas rotas.
Estados vazios e recursos bloqueados são necessários para testar as restrições,
e não devem ser eliminados artificialmente. Não se declara cobertura de 100%.
