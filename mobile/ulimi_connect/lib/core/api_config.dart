import 'config/app_config.dart';

/// Centralised API configuration for the Farmer app.
///
/// Base URL and compile-time tokens are read from `--dart-define` flags.
/// At runtime the auth service replaces the token after OTP login.
class ApiConfig {
  ApiConfig._();

  static String get baseUrl => AppConfig.normalizedBaseUrl;

  /// Pre-seeded access token (useful for dev builds).
  static const seedToken = String.fromEnvironment(
    'ULIMI_CONNECT_ACCESS_TOKEN',
  );

  /// Pre-seeded farmer UUID (useful for dev builds).
  static const seedFarmerId = String.fromEnvironment(
    'ULIMI_CONNECT_FARMER_ID',
  );
}
