import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:teste_app/core/realtime_sync.dart';

void main() {
  test('post event bypasses global account and feed refresh', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    WebSocket? socket;
    server.listen((request) async {
      socket = await WebSocketTransformer.upgrade(request);
      socket!.listen((_) {
        socket!.add(
          jsonEncode({
            'type': 'invalidate',
            'posts': ['p1'],
          }),
        );
      });
    });
    var full = 0;
    final done = Completer<List<String>>();
    final sync = RealtimeSync(
      baseUrl: 'http://127.0.0.1:${server.port}',
      token: () async => 'token',
      onChange: () async {
        full++;
      },
      onPosts: (ids) async {
        if (!done.isCompleted) done.complete(ids);
      },
    );
    addTearDown(() async {
      sync.stop();
      await socket?.close();
      await server.close(force: true);
    });
    sync.start();
    expect(await done.future.timeout(const Duration(seconds: 3)), ['p1']);
    expect(full, 0);
  });
  test(
    'authenticates in first frame, coalesces events and reconnects',
    () async {
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      final connections = <WebSocket>[];
      final tokens = <String>[];
      final queries = <String>[];
      final done = Completer<void>();
      server.listen((request) async {
        queries.add(request.uri.query);
        final socket = await WebSocketTransformer.upgrade(request);
        connections.add(socket);
        socket.listen((frame) {
          tokens.add((jsonDecode(frame as String) as Map)['token'] as String);
          socket.add(jsonEncode({'type': 'invalidate'}));
          socket.add(jsonEncode({'type': 'invalidate'}));
          if (!done.isCompleted) done.complete();
        });
      });
      int changed = 0;
      final sync = RealtimeSync(
        baseUrl: 'http://127.0.0.1:${server.port}',
        token: () async => 'private-token',
        onChange: () async {
          changed++;
        },
      );
      addTearDown(() async {
        sync.stop();
        for (final socket in connections) {
          await socket.close();
        }
        await server.close(force: true);
      });
      sync.start();
      await done.future.timeout(const Duration(seconds: 4));
      await Future<void>.delayed(const Duration(milliseconds: 350));
      expect(changed, 1);
      expect(tokens, ['private-token']);
      expect(queries, ['']);
      await connections.first.close();
      await Future<void>.delayed(const Duration(seconds: 2));
      expect(connections.length, 2);
      expect(changed, 2);
      sync.stop();
      final count = changed;
      await Future<void>.delayed(const Duration(milliseconds: 350));
      expect(changed, count);
    },
  );

  test('logout cancels an authentication still in flight', () async {
    final pending = Completer<String?>();
    var connections = 0;
    final sync = RealtimeSync(
      baseUrl: 'https://api.example.org',
      token: () => pending.future,
      onChange: () async {},
      connect: (_) {
        connections++;
        throw StateError('Must not connect');
      },
    );
    sync.start();
    sync.stop();
    pending.complete('old-account-token');
    await Future<void>.delayed(Duration.zero);
    expect(connections, 0);
  });
}
