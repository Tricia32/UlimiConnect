import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:ulimi_connect/core/l10n/farmer_localization.dart';
import 'package:ulimi_connect/core/theme.dart';
import 'package:ulimi_connect/main.dart';

const MethodChannel _secureStorageChannel =
    MethodChannel('plugins.it_nomads.com/flutter_secure_storage');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      ..setMockMethodCallHandler(_secureStorageChannel, (_) async => null)
      // Keep app startup independent of the host filesystem.
      ..setMockMethodCallHandler(
        const MethodChannel('plugins.flutter.io/path_provider'),
        (_) async => null,
      );
  });

  testWidgets(
      'Language menu keeps Flutter controls usable after each selection',
      (tester) async {
    final controller = FarmerLocalizationController();
    await controller.load();
    await tester.pumpWidget(
      UlimiConnectApp(
        apiUrl: 'https://example.com',
        localizationController: controller,
      ),
    );
    await tester.pump();
    final navigator =
        tester.state<NavigatorState>(find.byType(Navigator).first);
    unawaited(
      navigator.push<void>(
        MaterialPageRoute<void>(
          builder: (_) =>
              const Scaffold(body: Center(child: LanguageMenuButton())),
        ),
      ),
    );
    await tester.pumpAndSettle();

    for (final code in ['bem', 'nya', 'ton', 'en']) {
      final option =
          controller.languageOptions.singleWhere((o) => o.code == code);
      await tester.tap(find.byType(LanguageMenuButton).last);
      await tester.pumpAndSettle();
      await tester.tap(
        find.widgetWithText(
          CheckedPopupMenuItem<String>,
          '${option.label} · ${option.name}',
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(controller.languageCode, code);
      expect(
        find.byTooltip(controller.t('common.selectLanguage')),
        findsWidgets,
      );
      final restored = FarmerLocalizationController();
      await restored.load();
      expect(restored.languageCode, code);
    }
  });

  testWidgets('App shell renders home view', (WidgetTester tester) async {
    final localizationController = FarmerLocalizationController();
    await localizationController.load();

    await tester.pumpWidget(
      UlimiConnectApp(
        apiUrl: 'https://example.com',
        localizationController: localizationController,
      ),
    );
    await tester.pumpAndSettle(
      const Duration(milliseconds: 50),
      EnginePhase.sendSemanticsUpdate,
      const Duration(seconds: 3),
    );

    expect(find.byType(MaterialApp), findsOneWidget);
  });
}
