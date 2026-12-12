import 'package:shared_preferences/shared_preferences.dart';

import 'config/app_config.dart';

/// Service for managing dynamic API URL configuration.
///
/// Allows users to switch between the Render cloud backend (NeonDB) and a
/// local development backend at runtime without rebuilding the app.
class ApiUrlService {
  static const String _keyApiUrl = 'ulimi_connect_api_url';
  static String get _defaultUrl => AppConfig.normalizedBaseUrl;

  /// Get the current normalized API URL from storage, or return default.
  static Future<String> getApiUrl() async {
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getString(_keyApiUrl);
    if (saved == null || saved.trim().isEmpty) {
      return _defaultUrl;
    }
    return AppConfig.normalizeApiUrl(saved);
  }

  /// Save a new API URL to storage (normalized to include `/api/v1`).
  static Future<String> setApiUrl(String url) async {
    final normalized = AppConfig.normalizeApiUrl(url);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_keyApiUrl, normalized);
    return normalized;
  }

  /// Reset to default URL.
  static Future<void> resetToDefault() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_keyApiUrl);
  }

  /// Validate URL format (basic check).
  static bool isValidUrl(String url) {
    final trimmed = url.trim();
    if (trimmed.isEmpty) return false;
    if (!trimmed.startsWith('http://') && !trimmed.startsWith('https://')) {
      return false;
    }
    try {
      final uri = Uri.parse(trimmed);
      return uri.host.isNotEmpty;
    } on Exception catch (_) {
      return false;
    }
  }

  /// Get default URL.
  static String getDefaultUrl() => _defaultUrl;
}
