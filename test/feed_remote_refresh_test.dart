import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:teste_app/core/api_client.dart';
import 'package:teste_app/models/models.dart';
import 'package:teste_app/state/app_state.dart';
import 'package:teste_app/screens/social/feed_screen.dart';
import 'package:teste_app/widgets/social/feed_skeleton.dart';
import 'package:teste_app/widgets/social/social_post_card.dart';

import 'audit_improvements_test.dart' show account, app, jsonResponse;

void main() {
  test(
    'rejected optimistic reaction restores state and releases pending lock',
    () async {
      var attempts = 0;
      final state = AppState(
        api: ApiClient(
          client: MockClient((r) async {
            attempts++;
            throw const ApiException('Operação rejeitada', 400);
          }),
        ),
      );
      addTearDown(state.dispose);
      const post = Publication(
        id: 'p',
        userId: 'a',
        author: 'Alice',
        text: '',
        likes: 0,
        liked: false,
      );
      final first = state.social.react(post);
      expect(state.social.postChange.value!.liked, isTrue);
      await expectLater(first, throwsA(isA<ApiException>()));
      expect(state.social.postChange.value!.liked, isFalse);
      await expectLater(state.social.react(post), throwsA(isA<ApiException>()));
      expect(attempts, 2);
    },
  );
  testWidgets(
    'optimistic reaction and targeted echo never fetch or remount feed',
    (tester) async {
      final ack = Completer<void>();
      var feeds = 0, states = 0;
      final state = AppState(
        api: ApiClient(
          client: MockClient((r) async {
            if (r.url.path == '/stories') return jsonResponse({'items': []});
            if (r.url.path.endsWith('/like')) {
              await ack.future;
              return jsonResponse({'likes': 1, 'liked': true});
            }
            if (r.url.path.endsWith('/state')) {
              states++;
              return jsonResponse({'likes': 1, 'liked': true, 'comments': 2});
            }
            feeds++;
            return jsonResponse({
              'items': [
                {
                  'id': 'p',
                  'user': 'a',
                  'author': {'name': 'Alice'},
                  'text': 'Minha descoberta',
                  'likes': 0,
                  'liked': false,
                },
              ],
            });
          }),
        ),
      )..account = account;
      addTearDown(state.dispose);
      await tester.pumpWidget(app(state, const Scaffold(body: FeedScreen())));
      await tester.pumpAndSettle();
      final card = tester.state(find.byType(SocialPostCard));
      await tester.ensureVisible(find.byTooltip('Dar impulso'));
      await tester.tap(find.byTooltip('Dar impulso'));
      await tester.pump();
      expect(find.byTooltip('Retirar impulso'), findsOneWidget); // before ACK
      await state.social.refreshPost('p'); // concurrent socket echo
      expect(states, 0); // deferred while local mutation is pending
      ack.complete();
      await tester.pumpAndSettle();
      expect(feeds, 1);
      expect(states, 1);
      expect(
        identical(card, tester.state(find.byType(SocialPostCard))),
        isTrue,
      );
      expect(find.byType(FeedSkeleton), findsNothing);
    },
  );

  testWidgets('comment refresh preserves list element and unsent draft', (
    tester,
  ) async {
    final state = AppState(
      api: ApiClient(
        client: MockClient(
          (r) async => jsonResponse({
            'items': [
              {'id': 'c', 'name': 'Alice', 'text': 'Gostei!'},
            ],
          }),
        ),
      ),
    )..account = account;
    addTearDown(state.dispose);
    await tester.pumpWidget(
      app(
        state,
        const CommentsScreen(
          post: Publication(
            id: 'p',
            userId: 'a',
            author: 'Alice',
            text: 'Descoberta',
            likes: 0,
            liked: false,
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byType(TextField),
      'Meu comentário ainda não enviado',
    );
    final list = tester.element(find.byType(ListView));
    state.social.postChange.value = const Publication(
      id: 'p',
      userId: 'a',
      author: 'Alice',
      text: '',
      likes: 0,
      liked: false,
      comments: 2,
    );
    await tester.pumpAndSettle();
    expect(identical(list, tester.element(find.byType(ListView))), isTrue);
    expect(find.text('Meu comentário ainda não enviado'), findsOneWidget);
  });
  testWidgets('remote reaction preserves feed, scroll and loaded pages', (
    tester,
  ) async {
    Completer<void>? pending;
    var likes = 0;
    Map<String, dynamic> post(int id) => {
      'id': 'p$id',
      'user': 'a',
      'author': {'name': 'Alice'},
      'text': 'Descoberta $id',
      'likes': likes,
      'liked': likes > 0,
    };
    final state = AppState(
      api: ApiClient(
        client: MockClient((r) async {
          if (r.url.path == '/stories') return jsonResponse({'items': []});
          if (r.url.path.endsWith('/like')) {
            likes = 1;
            return jsonResponse({'liked': true, 'likes': 1});
          }
          if (r.url.path == '/posts') {
            if (pending != null) await pending.future;
            final older = r.url.queryParameters['cursor'] != null;
            return jsonResponse({
              'items': [post(older ? 2 : 1)],
              'nextCursor': older ? null : 'older',
            });
          }
          throw StateError(r.url.path);
        }),
      ),
    )..account = account;
    addTearDown(state.dispose);
    await tester.pumpWidget(app(state, const Scaffold(body: FeedScreen())));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byTooltip('Dar impulso').first);
    await tester.tap(find.byTooltip('Dar impulso').first);
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Carregar mais'));
    await tester.tap(find.text('Carregar mais'));
    await tester.pumpAndSettle();
    expect(find.text('Descoberta 2'), findsOneWidget);
    final list = tester.widget<ListView>(find.byType(ListView).first);
    final controller = list.controller!;
    final offset = controller.offset;
    pending = Completer<void>();
    state.social.invalidate(); // Same signal as the WebSocket.
    await tester.pump();
    expect(find.byType(FeedSkeleton), findsNothing);
    expect(find.text('Descoberta 2'), findsOneWidget);
    expect(controller.hasClients, isTrue);
    expect(controller.offset, offset);
    final gate = pending;
    pending = null;
    gate.complete();
    await tester.pumpAndSettle();
    expect(find.text('Descoberta 2'), findsOneWidget);
    expect(controller.offset, offset);
    expect(tester.takeException(), isNull);
  });
}
