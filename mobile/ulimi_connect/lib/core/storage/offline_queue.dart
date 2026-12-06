import 'dart:convert';

import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart' as sql;

class OfflineQueue {
  OfflineQueue._(this._db);
  final sql.Database _db;

  static Future<OfflineQueue> open(String dbPath) async {
    final db = await sql.openDatabase(
      p.join(dbPath, 'ulimi_connect_queue.db'),
      version: 1,
      onCreate: (db, version) async {
        await db.execute('''
          CREATE TABLE offline_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT 'POST',
            path TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '{}',
            created_at INTEGER NOT NULL,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            synced INTEGER NOT NULL DEFAULT 0,
            last_error TEXT
          )
        ''');
        await db.execute(
            'CREATE INDEX idx_queue_synced ON offline_queue(synced)');
      },
    );
    return OfflineQueue._(db);
  }

  Future<int> enqueue({
    required String kind,
    String method = 'POST',
    required String path,
    required Map<String, dynamic> body,
  }) async {
    return _db.insert('offline_queue', {
      'kind': kind,
      'method': method,
      'path': path,
      'body': jsonEncode(body),
      'created_at': DateTime.now().millisecondsSinceEpoch,
      'synced': 0,
    });
  }

  Future<List<Map<String, dynamic>>> getPending({int limit = 100}) async {
    return _db.query(
      'offline_queue',
      where: 'synced = ?',
      whereArgs: [0],
      orderBy: 'id ASC',
      limit: limit,
    );
  }

  Future<int> getPendingCount() async {
    final result = await _db.rawQuery(
        'SELECT COUNT(*) as cnt FROM offline_queue WHERE synced = 0');
    return result.first['cnt'] as int? ?? 0;
  }

  Future<void> markSynced(int id) async {
    await _db.update('offline_queue', {'synced': 1}, where: 'id = ?', whereArgs: [id]);
  }

  Future<void> markFailed(int id, String error) async {
    await _db.rawUpdate(
      'UPDATE offline_queue SET synced = 2, last_error = ?, attempt_count = attempt_count + 1 WHERE id = ?',
      [error, id],
    );
  }

  Future<void> incrementAttempt(int id) async {
    await _db.rawUpdate(
      'UPDATE offline_queue SET attempt_count = attempt_count + 1 WHERE id = ?',
      [id],
    );
  }

  Future<void> deleteById(int id) async {
    await _db.delete('offline_queue', where: 'id = ?', whereArgs: [id]);
  }

  Future<void> purgeOld(int olderThanDays) async {
    final cutoff = DateTime.now()
        .subtract(Duration(days: olderThanDays))
        .millisecondsSinceEpoch;
    await _db.delete(
      'offline_queue',
      where: 'synced = 1 AND created_at < ?',
      whereArgs: [cutoff],
    );
  }

  Future<void> close() => _db.close();
}
