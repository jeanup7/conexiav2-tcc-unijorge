import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:teste_app/core/api_client.dart';
import 'package:teste_app/state/app_state.dart';
import 'package:teste_app/screens/social/feed_screen.dart';
import 'package:teste_app/widgets/social/feed_skeleton.dart';

import 'audit_improvements_test.dart' show account, app, jsonResponse;

void main() {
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
