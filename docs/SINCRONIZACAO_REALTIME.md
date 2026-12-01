# Sincronização Web e Android

## Diagnóstico

As configurações de release já apontavam para a mesma API Railway e o mesmo projeto
Firebase. Não há aplicativos Web e Mobile independentes: ambos são builds do mesmo
cliente Flutter em `lib/`. O SQLite autoritativo permanece no volume `/data` do Railway.
O problema era a ausência de avisos remotos: `SocialRepository.revision` era local,
`FutureBuilder` mantinha snapshots e o chat dependia de consultas a cada oito segundos.
Os dados do `PreviewStore` continuam apenas na prévia explícita, separada das contas
autenticadas, inclusive das contas demo reais do seed.

## Implementação

O runtime HTTP agora usa aiohttp para servir REST e WebSocket `/sync` na mesma porta.
A lógica HTTP, as transações e as autorizações REST foram preservadas no adaptador.
A primeira mensagem autentica com ID token; tokens não são colocados na URL. A origem
Web é validada explicitamente, pois WebSocket não é protegido por CORS automaticamente.
Há timeout de autenticação, limites de conexões e revalidação de identidade.

Após uma mutação confirmada, o servidor muda uma revisão em memória. Os sockets
conectados recebem somente `{"type":"invalidate"}`, nunca perfis, mensagens, IDs de
terceiros ou decisões administrativas. O cliente recarrega `/me` e os recursos visíveis
pelas mesmas rotas autorizadas. Notificações de reação/comentário são persistidas;
as de mensagens já existiam. Um aviso discreto aparece para novas notificações enquanto
o aplicativo está aberto. Leituras e registros de exposição do feed não disparam esse
aviso global, evitando ciclos de recarga.

O cliente mantém um canal por sessão em primeiro plano, agrupa eventos próximos,
reconecta com espera progressiva e variação aleatória e renova a conexão periodicamente.
Logout/troca de conta cancelam a conexão anterior. Retornar ao primeiro plano recarrega
dados e reconecta. Cada conexão nova recebe uma invalidação inicial, recuperando alterações
ocorridas offline ou durante um reinício. Não é um log de eventos nem entrega exatamente
uma vez: o estado é recuperado da API. O polling existente fica como contingência no chat
e nas verificações de permissões.

Listas compartilhadas, feed, chat, perfil, administração, revisão de cadastro e painéis
familiares/escolares escutam a revisão. A atualização preserva os formulários e a navegação;
perder autorização fecha o acesso social pelo controle de sessão já existente.

## Limites operacionais

- Uma instância/processo com SQLite e volume persistente. Não aumentar réplicas com
  esta revisão em memória. Para múltiplos processos, usar um broker compartilhado
  (por exemplo Redis) e reavaliar a persistência antes de escalar.
- Avisos de invalidação são globais e sem conteúdo, com recargas autorizadas. Esse
  desenho é adequado ao ambiente atual; para maior escala, segmentar por destinatário.
- Aplicativo fechado/suspenso não recebe push do sistema operacional. Isso exige
  integração adicional com FCM/APNs. Ao reabrir, o estado é recuperado.
- Expiração de Recortes e capturas continua regida pelo servidor; o polling de
  permissões permanece como contingência. WebSockets não substituem essas regras.
- Configurações debug podem apontar para API local; use os arquivos de release para
  comparar dispositivos com o ambiente publicado.

## Validação e publicação

`scripts/check_shared_environment.py` verifica API e autenticação iguais entre os
arquivos públicos de configuração Web/Android, preservando APP_IDs específicos.

`backend/test_realtime.py` utiliza HTTP e WebSockets de verdade em servidor local
isolado, com identidades simuladas: três conexões, feed, Recortes, mensagens, reações,
comentários, aprovação de cadastro, suspensão, origem indevida, token inválido/revogado,
reconexão e ausência de eventos após operação rejeitada. `test/realtime_sync_test.dart`
testa primeiro frame, agrupamento, reconexão e cancelamento durante autenticação.
Não são testes físicos entre celulares nem validação do proxy Railway publicado.

Após revisão, publicar o back-end e o build Web e instalar um novo APK. Não é necessário
criar banco/volume nem migrar usuários. Builds antigos continuam REST, mas não terão
o listener. Fazer teste de aceitação com duas contas autorizadas em dispositivos reais.

## Arquivos desta alteração

| Arquivo | Responsabilidade |
| --- | --- |
| `backend/realtime.py` | HTTP assíncrono e WebSocket autenticado |
| `backend/production.py` | Ativação do transporte no Railway |
| `backend/server.py` | Mesmo transporte no servidor local |
| `backend/service.py` | Aviso após commit e notificações sociais |
| `backend/requirements.txt` | Dependência aiohttp |
| `lib/core/realtime_sync.dart` | Conexão, autenticação, reconexão e agrupamento |
| `lib/main.dart` | Sessão, ciclo de vida, permissões e aviso de notificações |
| `lib/widgets/common.dart` | Atualização remota de listas e mixin de snapshots |
| `lib/screens/social/messages_screen.dart` | Atualização do chat aberto |
| `lib/screens/social/user_profile_screen.dart` | Atualização do perfil consultado |
| `lib/screens/admin_screen.dart` | Moderação, resumo e usuários |
| `lib/screens/enrollment_review_screen.dart` | Fila e situação das revisões |
| `lib/screens/painel_responsavel_screen.dart` | Situação e vínculos familiares |
| `lib/screens/family_activity_screen.dart` | Snapshot do acompanhamento familiar |
| `lib/screens/school_screen.dart` | Vínculos e acompanhamento escolar |
| `pubspec.yaml` e `pubspec.lock` | Dependência WebSocket multiplataforma |
| `scripts/check_shared_environment.py` | Verificação de ambiente Web/Android |
| `backend/test_realtime.py` | Integração HTTP/WebSocket e segurança |
| `test/realtime_sync_test.dart` | Ciclo de vida do cliente de sincronização |
| `docs/SINCRONIZACAO_REALTIME.md` | Desenho, limites e validação |

Resultados locais: suíte Python com 197 testes (194 aprovados, 3 ignorados),
90 testes Flutter aprovados e análise estática sem problemas. Os dois testes do
cliente WebSocket foram repetidos após o ajuste de recuperação de falha REST.
Builds de release Web e Android concluídos. APK com assinatura v2 verificada,
copiado para `C:\Users\Pc\Downloads\Conexia-sincronizacao-2026-12-01.apk`.
Esses resultados não significam publicação: Git, Railway e Firebase Hosting ainda
precisam receber as alterações; o teste físico entre dispositivos fica para essa etapa.


## Correção de atualizações de curtidas e comentários

A invalidação global descrita acima foi refinada: curtidas e comentários agora
produzem avisos `invalidate` com uma lista de IDs de publicações visíveis ao assinante.
A API verifica a conta ativa e a visibilidade antes de incluir qualquer ID. Um buffer
limitado de 128 eventos permite agrupar mudanças sem perder eventos de segurança;
reconexão ou histórico indisponível exigem uma revalidação completa.

O cliente trata os avisos de publicação em `onPosts`, sem recarregar `/me` ou `/posts`.
O endpoint autorizado `/posts/{id}/state` fornece curtidas, estado individual e total de
comentários. A curtida é otimista, com reversão em erro e proteção contra eco remoto
concorrente. Comentários mantêm controlador e lista estáveis; a chave dinâmica foi
substituída por um sinal de atualização. O contador de comentários faz parte do modelo.
Notificações têm um sinal próprio, independente do feed. Bloqueios, moderação e
alterações de permissão continuam na revalidação completa.

Na revisão anterior do Git, os pontos causais eram `backend/realtime.py:58`
(aviso global), `lib/main.dart:129-131` (recarregar conta e invalidar todos os recursos)
e `lib/screens/social/feed_screen.dart:1008` (chave variável da lista de comentários).
Não havia um formulário HTML nem `location.reload()` nesse caminho; a interface é Flutter.

Testes adicionais comprovam: curtida antes do ACK, um único fetch inicial do feed,
identidade do State do card preservada, rascunho e elemento da lista de comentários
preservados, eventos segmentados sem atualização global e ausência de IDs privados
para contas não autorizadas. É necessário publicar API e Web e gerar novo APK juntos.
