import 'package:shared_preferences/shared_preferences.dart';

import 'config/app_config.dart';

/// Service for managing dynamic API URL configuration.
///
/// Allows users to change the backend server URL at runtime,
/// solving the hardcoded IP address problem.
class ApiUrlService {
  static const String _keyApiUrl = 'ulimi_connect_api_url';
  static String get _defaultUrl => AppConfig.normalizedBaseUrl;

  /// Get the current API URL from storage, or return default.
  static Future<String> getApiUrl() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(_keyApiUrl) ?? _defaultUrl;
  }

  /// Save a new API URL to storage.
  static Future<void> setApiUrl(String url) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_keyApiUrl, url);
  }

  /// Reset to default URL.
  static Future<void> resetToDefault() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_keyApiUrl);
  }

  /// Validate URL format (basic check).
  static bool isValidUrl(String url) {
    if (url.isEmpty) return false;
    
    // Must start with http:// or https://
    if (!url.startsWith('http://') && !url.startsWith('https://')) {
      return false;
    }
    
    // Try to parse as URI
    try {
      final uri = Uri.parse(url);
      return uri.host.isNotEmpty;
    } on Exception catch (_) {
      return false;
    }
  }

  /// Get default URL.
  static String getDefaultUrl() => _defaultUrl;
}
