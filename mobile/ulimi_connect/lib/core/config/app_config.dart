/// Build-time configuration for the Ulimi Connect app.
///
/// The default targets a backend on the development computer, reached from a
/// USB phone or an emulator after `adb reverse tcp:8000 tcp:8000`.
///
/// Override for staging or a backend on another host:
///   flutter run --dart-define=BASE_URL=https://example.com/api/v1
class AppConfig {
  AppConfig._();

  static const String _defaultApiBase = 'http://127.0.0.1:8000/api/v1';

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
