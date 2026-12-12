import 'package:flutter/foundation.dart' show kReleaseMode;

/// Build-time and default API configuration for the Ulimi Connect farmer app.
///
/// - Release builds default to the Render production API (backed by Neon PostGIS).
/// - Debug builds default to `http://127.0.0.1:8000/api/v1` (local backend
///   connected to Neon PostGIS, reached via `adb reverse tcp:8000 tcp:8000`).
/// - Override either at build/run time with:
///     flutter run --dart-define=BASE_URL=https://your-api.onrender.com/api/v1
///   or:
///     flutter build apk --release --dart-define-from-file=config/prod.json
class AppConfig {
  AppConfig._();

  static const String productionApiBase =
      'https://ulimi-connect-api.onrender.com/api/v1';

  static const String localApiBase = 'http://127.0.0.1:8000/api/v1';

  static String get _defaultApiBase =>
      kReleaseMode ? productionApiBase : localApiBase;

  static const String baseUrl = String.fromEnvironment('BASE_URL');

  static String normalizeApiUrl(String raw) {
    var value = raw.trim();
    while (value.endsWith('/')) {
      value = value.substring(0, value.length - 1);
    }
    if (value.isEmpty) {
      return _defaultApiBase;
    }
    if (value.endsWith('/api/v1')) {
      return value;
    }
    return '$value/api/v1';
  }

  static String get normalizedBaseUrl => normalizeApiUrl(baseUrl);
}
