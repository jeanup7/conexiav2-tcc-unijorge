import 'dart:async';
import 'dart:convert';
import 'dart:math';

import 'package:web_socket_channel/web_socket_channel.dart';

/// One authenticated channel per foreground session, shared by every screen.
class RealtimeSync {
  RealtimeSync({
    required this.baseUrl,
    required this.token,
    required this.onChange,
    this.onPosts,
    WebSocketChannel Function(Uri)? connect,
  }) : connect = connect ?? WebSocketChannel.connect;

  final String baseUrl;
  final Future<String?> Function() token;
  final Future<void> Function() onChange;
  final Future<void> Function(List<String>)? onPosts;
  final Set<String> _posts = {};
  bool _full = false;
  final WebSocketChannel Function(Uri) connect;
  WebSocketChannel? _channel;
  StreamSubscription<dynamic>? _subscription;
  Timer? _retry, _renew, _debounce;
  int _generation = 0, _attempt = 0;
  bool _active = false, _running = false, _queued = false;
  final _random = Random();

  void start() {
    if (_active) return;
    _active = true;
    unawaited(_open(++_generation));
  }

  Future<void> _open(int generation) async {
    try {
      final access = await token();
      if (!_active || generation != _generation) return;
      if (access == null) throw StateError('No session');
      final base = Uri.parse(baseUrl);
      final channel = connect(
        base.replace(
          scheme: base.scheme == 'https' ? 'wss' : 'ws',
          path: '${base.path}/sync',
          query: null,
          fragment: null,
        ),
      );
      _channel = channel;
      await channel.ready.timeout(const Duration(seconds: 12));
      if (!_active || generation != _generation) {
        unawaited(channel.sink.close());
        return;
      }
      channel.sink.add(jsonEncode({'token': access}));
      _subscription = channel.stream.listen(
        (frame) {
          if (!_active || generation != _generation) return;
          try {
            final event = jsonDecode(frame as String);
            if (event is Map && event['type'] == 'invalidate') {
              if (event['posts'] is List && onPosts != null) {
                _posts.addAll((event['posts'] as List).cast<String>());
              } else {
                _full = true;
              }
              _attempt = 0;
              _debounce?.cancel();
              _debounce = Timer(const Duration(milliseconds: 200), _changed);
            }
          } catch (_) {
            /* Ignore malformed events; REST remains authoritative. */
          }
        },
        onError: (Object _) => _reconnect(generation),
        onDone: () => _reconnect(generation),
        cancelOnError: true,
      );
      _renew = Timer(const Duration(minutes: 45), () => _reconnect(generation));
    } catch (_) {
      _reconnect(generation);
    }
  }

  void _changed() {
    if (!_active) return;
    if (_running) {
      _queued = true;
      return;
    }
    _running = true;
    final generation = _generation;
    final full = _full;
    final posts = _posts.toList();
    _full = false;
    _posts.clear();
    unawaited(
      (full || onPosts == null ? onChange() : onPosts!(posts))
          .catchError((Object _) {
            // A socket can remain open while REST briefly fails. Reconnect to
            // recover a fresh snapshot instead of waiting for another mutation.
            _reconnect(generation);
          })
          .whenComplete(() {
            _running = false;
            if (_queued) {
              _queued = false;
              _changed();
            }
          }),
    );
  }

  void _reconnect(int generation) {
    if (!_active || generation != _generation) return;
    final next = ++_generation;
    _renew?.cancel();
    unawaited(_subscription?.cancel());
    unawaited(_channel?.sink.close());
    _subscription = null;
    _channel = null;
    final seconds = min(30, 1 << min(_attempt++, 5));
    _retry = Timer(
      Duration(milliseconds: seconds * 1000 + _random.nextInt(500)),
      () {
        if (_active && next == _generation) unawaited(_open(next));
      },
    );
  }

  void stop() {
    _active = false;
    _generation++;
    _retry?.cancel();
    _renew?.cancel();
    _debounce?.cancel();
    unawaited(_subscription?.cancel());
    unawaited(_channel?.sink.close());
    _subscription = null;
    _channel = null;
    _queued = false;
    _posts.clear();
    _full = false;
  }
}
