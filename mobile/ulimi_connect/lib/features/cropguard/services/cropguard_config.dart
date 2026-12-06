class CropGuardConfig {
  static const apiBaseUrl = String.fromEnvironment(
    'ULIMI_CONNECT_API_URL',
    defaultValue: 'http://10.0.2.2:8000',
  );

  static const farmerId = String.fromEnvironment(
    'ULIMI_CONNECT_FARMER_ID',
  );

  static const accessToken = String.fromEnvironment(
    'ULIMI_CONNECT_ACCESS_TOKEN',
  );

  static bool get hasUploadSession =>
      farmerId.trim().isNotEmpty && accessToken.trim().isNotEmpty;
}
