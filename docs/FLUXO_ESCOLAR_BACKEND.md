# Acompanhamento escolar autorizado — backend

## Conta de tutor para QA

`backend/create_tutor_test_account.py` provisiona uma identidade adulta fictícia
no Firebase `conexiabeta2` e registra o perfil pela mesma rota `/auth/firebase`
usada pelo aplicativo. Requer `CONEXIA_DEV=1`, `FIREBASE_PROJECT_ID=conexiabeta2`,
`GOOGLE_APPLICATION_CREDENTIALS` e `QA_PASSWORD` com pelo menos 12 caracteres.
Execute na raiz: `python backend/create_tutor_test_account.py`.

O script faz backup SQLite antes das alterações, recusa conflitos de identidade,
não redefine senhas existentes e valida login, ausência de privilégio administrativo
e consultas escolares. Os acessos ficam fora do Git em
`~/Downloads/Conexia-acessos-tutor.json`. A confirmação de e-mail é simulada somente
para essa identidade reservada de QA, cujo endereço não tem caixa postal.

Criar essa conta não concede acesso a alunos. Para testar a jornada, responsável
e tutor primeiro estabelecem um contato aprovado. O responsável seleciona o menor,
convida esse contato em **Convidar tutor**, o tutor aceita em **Área do tutor**,
e a família ativa o modo compartilhado. Não existe papel global que permita ao
tutor consultar todos os menores.

Para popular a lista do tutor com as três famílias fictícias existentes, execute
`python backend/seed_tutor_students.py` no mesmo ambiente de QA. O script lê os
acessos externos, confere os namespaces Firebase, faz backup e usa as rotas de
convite, aceite e compartilhamento com escopo `summary`. Não altera Lucas.
Para essas três identidades reservadas, caso não haja revisão anterior, cria
uma aprovação cadastral **sintética de QA**, registrada como
`qa.fixture.approved`, com revisor nulo e motivo explícito: não houve captura
nem revisão humana. Não substitui revisões existentes, permissões revogadas
ou compartilhamento pausado. Não cria visualizações fictícias de conteúdo.
O resultado fica em `~/Downloads/Conexia-tutor-alunos-teste.json`, fora do Git.

`python backend/seed_tutor_classroom.py` amplia esse cenário para sete alunos:
adiciona AliceInventa, MiguelCiencia, HelenaEmNotas e DaviEmMovimento, cada um
vinculado a um responsável do lote adulto de QA. Exige também `QA_PASSWORD`.
Os quatro novos vínculos têm escopo `history`; os três anteriores preservam
`summary`. São gerados 231 registros simulados de exposição a categorias no
feed, não tarefas escolares, notas ou prova de aprendizagem. Os novos vínculos
e seus registros possuem uma linha do tempo fictícia de uma semana, identificada
na auditoria como `qa.synthetic.timeline`; nos vínculos anteriores, os registros
respeitam a autorização já existente. Não altera o filtro temporal da API.
As linhas de atividade usam prefixo `conexia-classroom-qa-v1` e não apontam
para publicações reais. `seed_runs` registra o manifesto e impede duplicação.
Não modifica Lucas nem restaura permissões escolares anteriores. Os acessos
novos e contagens ficam em `~/Downloads/Conexia-acessos-turma-teste.json`.

## Interpretação do quadro

O fluxo implementado é: responsável -> convite -> aceite do tutor -> modo
compartilhado -> consulta limitada -> pausa/revogação, com registros de ações.
O aluno consulta seus próprios vínculos, modo e registros. O tutor é uma conta
adulta verificada convidada para um aluno específico; não é um administrador.

Anotações ambíguas como “coordenadores”, “processos BL” e “exposto” não foram
transformadas em permissões globais. Não existe publicação pública de dados de
menores. A identidade profissional do tutor não é certificada pelo sistema:
a escolha e autorização pertencem ao responsável atual. Cadastro institucional,
turmas e coordenação escolar exigem um fluxo próprio antes de conceder acesso.

## Estados e permissões

- Padrão: `guardian_only` (somente família).
- `shared`: permite acesso dos tutores que aceitaram convites ativos.
- `paused`: interrompe o acesso escolar; não pausa o login/feed do aluno.
- Convites: `pending`, `active`, `declined`, `expired`, `revoked`.
- Convite pendente expira em sete dias. Revogado não pode ser reaceito.
- Escopos `summary` (categorias/contagem) e `history` (categorias/horários,
  últimos 50 registros). Nenhum deles fornece texto, fotos ou mensagens privadas.
- A consulta começa após o aceite e a última ativação do modo compartilhado.
  Não revela histórico anterior nem o período em que o modo estava pausado.
- Para ampliar escopo, revogue o vínculo e envie novo convite com novo aceite.
- Vínculo familiar pausado, troca de responsável, bloqueio, suspensão e chegada
  à maioridade impedem o acesso. São reavaliados a cada requisição.
- Os convites são internos ao app; nenhuma mensagem de e-mail é enviada.
- A API exige contato aprovado recíproco entre responsável e tutor tanto no
  envio de um novo convite quanto no aceite; a restrição não depende da tela.
- Métricas ignoram datas futuras. A resposta identifica registros sintéticos
  com `simulatedCount` e marca itens simulados do histórico. A interface mostra
  o aviso de teste e distingue visualizações de tarefas escolares.
- A lista do tutor atualiza ao retomar o aplicativo e a cada 30 segundos em
  primeiro plano; as permissões continuam sendo verificadas a cada requisição.

## Endpoints (token Firebase/Bearer da conta correspondente)

| Método | Caminho | Quem / ação |
|---|---|---|
| POST | `/school/children/{childId}/tutors` | Responsável convida tutor |
| GET | `/school/invitations` | Tutor consulta seus convites pendentes |
| POST | `/school/invitations/{inviteId}/decision` | Tutor aceita ou recusa |
| PATCH | `/school/children/{childId}/privacy` | Responsável escolhe modo |
| GET | `/school/children/{childId}/privacy` | Responsável ou aluno consulta modo |
| GET | `/school/children/{childId}/tutors` | Responsável ou aluno consulta vínculos |
| DELETE | `/school/children/{childId}/tutors/{inviteId}` | Responsável revoga |
| GET | `/school/students` | Tutor lista somente alunos acessíveis |
| GET | `/school/children/{childId}/activity?days=7` | Tutor autorizado consulta atividade |
| GET | `/school/children/{childId}/audit` | Responsável ou aluno consulta eventos |

Corpo do convite:
```json
{"tutorId":"ID_DA_CONTA_ADULTA","scope":"summary","consent":true,"consentVersion":"school-v1"}
```
Aceite: `{"accept":true}`. Recusa: `{"accept":false}`.
Modo: `{"mode":"shared"}` (ou `guardian_only` / `paused`).
Atividade aceita `days=7` ou `days=30`. Usa os registros já existentes do feed,
que não significam interesse ou aprovação do conteúdo.

## Persistência e segurança

Tabelas aditivas: `tutor_links`, `school_privacy`, `school_audit`. Índice único
impede convites simultâneos para o mesmo aluno/tutor. Repetir o mesmo convite
retorna o vínculo existente; um escopo diferente exige revogação. Transações do
Service mantêm alterações e auditoria atômicas. Limite: 20 convites/hora por
responsável. Listagens têm limite de 100 itens, histórico de atividade de 50.

`/me/export` inclui vínculos escolares da própria conta, preferências do aluno
e ações próprias. Exclusão usa chaves estrangeiras em cascata; o ator de um evento
fica nulo se excluído. Auditoria escolar registra evento e horário, sem copiar
conteúdo do feed, senhas ou tokens. É preservada até a exclusão do aluno; uma
política institucional de retenção ainda deve ser definida antes de produção.

Estas são medidas técnicas de privacidade, não certificação de conformidade
com a LGPD. O produto ainda precisa definir responsabilidades institucionais,
termos e processos de atendimento apropriados ao uso real.

## Integração e testes

Reinicie a API para carregar as rotas e aplicar a migração aditiva. Nenhuma conta
existente vira tutor automaticamente.
O acompanhamento familiar já existente continua independente.

As telas Flutter agora consomem estes endpoints: o painel da família abre o
acompanhamento de cada menor, a opção “Área do tutor” reúne convites e alunos,
e o menor consulta seus próprios vínculos sem poder alterar permissões.
O seletor de tutor usa `GET /school/tutor-candidates`, que retorna somente
contatos adultos aprovados, sem e-mails ou datas de nascimento.

Testes: `python -m unittest discover -s backend`. `test_school.py` cobre
consentimento, aceite, modo padrão, expiração, destinatário, revogação, mudança de
escopo, isolamento familiar, chats, bloqueios, suspensão, minimização, exportação
e cascata de exclusão.
