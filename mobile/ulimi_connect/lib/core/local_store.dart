import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';

/// Persists auth session, user profile cache, and app preferences.
class LocalStore {
  static const _sessionKey = 'farmer_auth_session';
  static const _profileKey = 'farmer_profile_cache';

  // ── Auth session ──────────────────────────────────────────────────

  Future<Map<String, dynamic>?> loadSession() async {
    final raw = await _getString(_sessionKey);
    if (raw == null) return null;
    final decoded = _decodeMap(raw);
    return decoded.isEmpty ? null : decoded;
  }

  Future<void> saveSession(Map<String, dynamic> session) async {
    await _setString(_sessionKey, jsonEncode(session));
  }

  Future<void> clearSession() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_sessionKey);
  }

  // ── Profile cache ─────────────────────────────────────────────────

  Future<Map<String, dynamic>?> loadProfile() async {
    final raw = await _getString(_profileKey);
    if (raw == null) return null;
    final decoded = _decodeMap(raw);
    return decoded.isEmpty ? null : decoded;
  }

  Future<void> saveProfile(Map<String, dynamic> profile) async {
    await _setString(_profileKey, jsonEncode(profile));
  }

  Future<void> clearProfile() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_profileKey);
  }

  // ── Helpers ───────────────────────────────────────────────────────

  Future<String?> _getString(String key) async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(key);
  }

  Future<void> _setString(String key, String value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(key, value);
  }

  Map<String, dynamic> _decodeMap(String? raw) {
    if (raw == null || raw.isEmpty) return const {};
    try {
      final decoded = jsonDecode(raw);
      if (decoded is Map) {
        return decoded.map((k, v) => MapEntry(k.toString(), v));
      }
    } on Exception catch (_) {}
    return const {};
  }
}
