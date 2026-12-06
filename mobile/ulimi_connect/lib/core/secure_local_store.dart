import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Persists auth session (in encrypted secure storage), profile cache,
/// and app preferences.
///
/// **Security**: Auth tokens are stored in the platform Keychain (iOS) /
/// EncryptedSharedPreferences (Android) via [FlutterSecureStorage].
/// Non-sensitive caches remain in [SharedPreferences] for performance.
class SecureLocalStore {
  SecureLocalStore({FlutterSecureStorage? secureStorage})
      : _secure = secureStorage ??
            const FlutterSecureStorage(
              aOptions: AndroidOptions(encryptedSharedPreferences: true),
              iOptions: IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device),
            );

  final FlutterSecureStorage _secure;

  // ── Keys ────────────────────────────────────────────────────────
  static const _sessionKey = 'farmer_auth_session';
  static const _profileKey = 'farmer_profile_cache';

  // ── Auth session (encrypted) ──────────────────────────────────

  Future<Map<String, dynamic>?> loadSession() async {
    try {
      final raw = await _secure.read(key: _sessionKey);
      if (raw == null || raw.isEmpty) return null;
      final decoded = _decodeMap(raw);
      return decoded.isEmpty ? null : decoded;
    } on Exception catch (e) {
      debugPrint('[SecureLocalStore] loadSession error: $e');
      return null;
    }
  }

  Future<void> saveSession(Map<String, dynamic> session) async {
    try {
      await _secure.write(key: _sessionKey, value: jsonEncode(session));
    } on Exception catch (e) {
      debugPrint('[SecureLocalStore] saveSession error: $e');
    }
  }

  Future<void> clearSession() async {
    try {
      await _secure.delete(key: _sessionKey);
    } on Exception catch (e) {
      debugPrint('[SecureLocalStore] clearSession error: $e');
    }
  }

  // ── Profile cache (non-sensitive — SharedPreferences) ─────────

  Future<Map<String, dynamic>?> loadProfile() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(_profileKey);
      if (raw == null) return null;
      final decoded = _decodeMap(raw);
      return decoded.isEmpty ? null : decoded;
    } on Exception catch (e) {
      debugPrint('[SecureLocalStore] loadProfile error: $e');
      return null;
    }
  }

  Future<void> saveProfile(Map<String, dynamic> profile) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(_profileKey, jsonEncode(profile));
    } on Exception catch (e) {
      debugPrint('[SecureLocalStore] saveProfile error: $e');
    }
  }

  Future<void> clearProfile() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.remove(_profileKey);
    } on Exception catch (e) {
      debugPrint('[SecureLocalStore] clearProfile error: $e');
    }
  }

  // ── Migration: move legacy plaintext session into secure storage ─

  Future<void> migrateFromLegacyStore() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final legacyRaw = prefs.getString('farmer_auth_session');
      if (legacyRaw == null || legacyRaw.isEmpty) return;

      final decoded = _decodeMap(legacyRaw);
      if (decoded.isNotEmpty) {
        await saveSession(decoded);
        await prefs.remove('farmer_auth_session');
        debugPrint('[SecureLocalStore] Migrated legacy session to secure storage');
      }
    } on Exception catch (e) {
      debugPrint('[SecureLocalStore] Migration error: $e');
    }
  }

  // ── Helpers ───────────────────────────────────────────────────

  Map<String, dynamic> _decodeMap(String? raw) {
    if (raw == null || raw.isEmpty) return const {};
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map<String, dynamic>) {
        return decoded.map(MapEntry.new);
      }
    } on Exception catch (e) {
      debugPrint('[SecureLocalStore] JSON decode error: $e');
    }
    return const {};
  }
}
