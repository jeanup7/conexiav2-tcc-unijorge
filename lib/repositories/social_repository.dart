import '../core/api_client.dart';
import '../models/models.dart';

import 'package:flutter/foundation.dart';

class SocialRepository {
  SocialRepository(this.api);
  final ApiClient api;
  final revision = ValueNotifier<int>(0);
  final postChange = ValueNotifier<Publication?>(null);
  final notifications = ValueNotifier<int>(0);
  final _pendingLikes = <String>{};
  final _dirty = <String>{};
  final _postReads = <String, int>{};
  bool _disposed = false;
  Future<void> refreshPost(String id) async {
    if (_pendingLikes.contains(id)) {
      _dirty.add(id);
      return;
    }
    final generation = (_postReads[id] ?? 0) + 1;
    _postReads[id] = generation;
    try {
      final value = await api.request('GET', '/posts/$id/state');
      if (_disposed || _postReads[id] != generation) return;
      if (_pendingLikes.contains(id)) {
        _dirty.add(id);
        return;
      }
      postChange.value = Publication(
        id: id,
        userId: '',
        author: '',
        text: '',
        likes: value['likes'] as int,
        liked: value['liked'] as bool,
        comments: value['comments'] as int? ?? 0,
      );
    } on ApiException catch (e) {
      if (e.status == 403 || e.status == 404) {
        invalidate();
        return;
      }
      rethrow;
    }
  }

  Future<void> react(Publication post) async {
    final version = api.sessionVersion;
    if (!_pendingLikes.add(post.id)) return;
    final next = post.copyWith(
      liked: !post.liked,
      likes: (post.likes + (post.liked ? -1 : 1)).clamp(0, 1 << 31),
    );
    postChange.value = next;
    try {
      final value = await api.request('POST', '/posts/${post.id}/like', {
        'liked': next.liked,
      });
      if (!_disposed && version == api.sessionVersion) {
        postChange.value = next.copyWith(
          likes: value['likes'] as int,
          liked: value['liked'] as bool,
        );
      }
    } catch (_) {
      if (!_disposed && version == api.sessionVersion) postChange.value = post;
      rethrow;
    } finally {
      _pendingLikes.remove(post.id);
      if (_dirty.remove(post.id) &&
          !_disposed &&
          version == api.sessionVersion) {
        await refreshPost(post.id);
      }
    }
  }

  void invalidate() => revision.value++;
  void dispose() {
    _disposed = true;
    revision.dispose();
    postChange.dispose();
    notifications.dispose();
  }

  Future<({List<Publication> items, String? cursor})> feed({
    bool stories = false,
    String? cursor,
    String? authorId,
  }) async {
    final query = Uri(queryParameters: {'cursor': ?cursor, 'user': ?authorId})
        .query;
    final value = await api.request(
      'GET',
      '${stories ? '/stories' : '/posts'}${query.isEmpty ? '' : '?$query'}',
    );
    return (
      items: (value['items'] as List)
          .map((p) => Publication.fromJson(p as Map<String, dynamic>))
          .toList(),
      cursor: value['nextCursor']?.toString(),
    );
  }

  Future<List<Map<String, dynamic>>> list(String path) async =>
      ((await api.request('GET', path))['items'] as List)
          .cast<Map<String, dynamic>>();
}
