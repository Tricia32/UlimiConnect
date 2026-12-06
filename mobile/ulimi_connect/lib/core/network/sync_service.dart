import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../api_client.dart';
import '../storage/offline_queue.dart';
import 'connectivity_helper.dart';

class SyncService {
  SyncService({
    required ApiClient apiClient,
    required OfflineQueue offlineQueue,
    this.maxAttempts = 5,
  })  : _apiClient = apiClient,
        _queue = offlineQueue;

  final ApiClient _apiClient;
  final OfflineQueue _queue;
  final int maxAttempts;

  StreamSubscription<bool>? _connectivitySub;
  bool _isSyncing = false;

  bool get isSyncing => _isSyncing;

  int _pendingCount = 0;
  int get pendingCount => _pendingCount;

  final _pendingCountController = StreamController<int>.broadcast();
  Stream<int> get onPendingCountChanged => _pendingCountController.stream;

  Future<void> startAutoSync() async {
    _connectivitySub?.cancel();
    _connectivitySub = ConnectivityHelper.stream.listen((connected) {
      if (connected && !_isSyncing) {
        processPendingQueue();
      }
    });
    _refreshPendingCount();
  }

  void stopAutoSync() {
    _connectivitySub?.cancel();
    _connectivitySub = null;
  }

  Future<void> _refreshPendingCount() async {
    _pendingCount = await _queue.getPendingCount();
    _pendingCountController.add(_pendingCount);
  }

  Future<void> processPendingQueue() async {
    if (_isSyncing) return;
    _isSyncing = true;

    try {
      final pending = await _queue.getPending();
      for (final item in pending) {
        final id = item['id'] as int;
        final method = item['method'] as String? ?? 'POST';
        final path = item['path'] as String? ?? '';
        final bodyStr = item['body'] as String? ?? '{}';
        final attempts = item['attempt_count'] as int? ?? 0;

        if (attempts >= maxAttempts) {
          await _queue.markFailed(id, 'Max retry attempts ($maxAttempts) exceeded');
          continue;
        }

        await _queue.incrementAttempt(id);
        try {
          Map<String, dynamic> body;
          try {
            body = jsonDecode(bodyStr) as Map<String, dynamic>;
          } on FormatException {
            await _queue.markFailed(id, 'Corrupt queue payload');
            continue;
          }

          if (method.toUpperCase() == 'PATCH') {
            final response = await _apiClient.patch(path, body: body);
            if (response.ok) {
              await _queue.markSynced(id);
            } else if (response.statusCode >= 400 && response.statusCode < 500) {
              await _queue.markFailed(id, 'HTTP ${response.statusCode}: ${response.data}');
            }
          } else {
            final response = await _apiClient.post(path, body: body);
            if (response.ok) {
              await _queue.markSynced(id);
            } else if (response.statusCode >= 400 && response.statusCode < 500) {
              await _queue.markFailed(id, 'HTTP ${response.statusCode}: ${response.data}');
            }
          }
        } on Exception catch (e) {
          debugPrint('[SyncService] Failed to sync item $id: $e');
          if (attempts + 1 >= maxAttempts) {
            await _queue.markFailed(id, e.toString());
          }
        }
      }

      await _queue.purgeOld(7);
      await _refreshPendingCount();
    } finally {
      _isSyncing = false;
    }
  }

  Future<void> enqueue(String kind, String path, Map<String, dynamic> body, {String method = 'POST'}) async {
    await _queue.enqueue(kind: kind, path: path, body: body, method: method);
    await _refreshPendingCount();
  }

  Future<void> deleteItem(int id) async {
    await _queue.deleteById(id);
    await _refreshPendingCount();
  }

  void dispose() {
    stopAutoSync();
    _pendingCountController.close();
    _queue.close();
  }
}
