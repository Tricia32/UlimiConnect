/// Build-time configuration for the Ulimi Connect app.
///
/// Override for local/staging:
///   flutter run --dart-define=BASE_URL=http://10.0.2.2:8000/api/v1
class AppConfig {
  AppConfig._();

  static const String _defaultApiBase = 'http://10.0.2.2:8000/api/v1';

  static const String baseUrl = String.fromEnvironment(
    'BASE_URL',
    defaultValue: _defaultApiBase,
  );

  static String get normalizedBaseUrl {
    final value = baseUrl.trim();
    if (value.isEmpty) {
      return _defaultApiBase;
    }
    if (value.endsWith('/api/v1')) {
      return value;
    }
    return '$value/api/v1';
  }
}
