import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:ulimi_connect/core/api_url_service.dart';
import 'package:ulimi_connect/core/config/app_config.dart';
import 'package:ulimi_connect/core/farmer_app_controller.dart';

const MethodChannel _secureStorageChannel =
    MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      ..setMockMethodCallHandler(_secureStorageChannel, (_) async => null)
      ..setMockMethodCallHandler(
        const MethodChannel('plugins.flutter.io/path_provider'),
        (_) async => null,
      );
  });

  test('AppConfig.normalizeApiUrl appends /api/v1 and strips trailing slashes', () {
    expect(
      AppConfig.normalizeApiUrl('https://ulimi-connect-api.onrender.com/'),
      'https://ulimi-connect-api.onrender.com/api/v1',
    );
    expect(
      AppConfig.normalizeApiUrl('https://ulimi-connect-api.onrender.com/api/v1/'),
      'https://ulimi-connect-api.onrender.com/api/v1',
    );
    expect(
      AppConfig.normalizeApiUrl('http://192.168.1.25:8000'),
      'http://192.168.1.25:8000/api/v1',
    );
  });

  test('FarmerAppController live-switches API base URL and persists it', () async {
    final controller = FarmerAppController();
    await controller.initialize();

    final updated = await controller.updateApiBaseUrl(
      'https://ulimi-connect-api.onrender.com',
    );
    expect(updated, 'https://ulimi-connect-api.onrender.com/api/v1');
    expect(
      controller.currentApiBaseUrl,
      'https://ulimi-connect-api.onrender.com/api/v1',
    );
    expect(
      await ApiUrlService.getApiUrl(),
      'https://ulimi-connect-api.onrender.com/api/v1',
    );

    final fallback = await controller.resetApiBaseUrl();
    expect(fallback, AppConfig.localApiBase);
    expect(controller.currentApiBaseUrl, AppConfig.localApiBase);
  });
}
