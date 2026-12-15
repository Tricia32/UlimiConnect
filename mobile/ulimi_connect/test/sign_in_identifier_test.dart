import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:ulimi_connect/core/farmer_app_controller.dart';
import 'package:ulimi_connect/core/l10n/farmer_localization.dart';
import 'package:ulimi_connect/features/auth/farmer_login_screen.dart';

import 'package:ulimi_connect/features/auth/forgot_password_screen.dart';

class LoginController extends FarmerAppController {
  String? identifier;

  @override
  Future<String?> requestPasswordReset(String identifier) async {
    this.identifier = identifier;
    return null;
  }

  @override
  Future<bool> requestOtp(
      {required String identifier, required String password}) async {
    this.identifier = identifier;
    return false;
  }
}

void main() {
  testWidgets('farmer uses phone only; driver has its own segment',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final controller = LoginController();
    await tester.pumpWidget(MultiProvider(
      providers: [
        ChangeNotifierProvider<FarmerAppController>.value(
          value: controller,
        ),
        ChangeNotifierProvider(create: (_) => FarmerLocalizationController()),
      ],
      child: MaterialApp(home: FarmerLoginScreen(onAuthenticated: () {})),
    ));
    await tester.pump();
    expect(find.text('Phone number'), findsWidgets);
    expect(find.byType(SwitchListTile), findsNothing);
    final fields = find.byType(TextField);
    await tester.enterText(fields.at(0), '0971234567');
    await tester.enterText(fields.at(1), 'password');
    await tester.ensureVisible(find.text('Send OTP'));
    await tester.tap(find.text('Send OTP'));
    await tester.pump();
    expect(controller.identifier, '0971234567');
    controller.identifier = null;
    for (final nrc in ['123456121', '123456/12/1']) {
      await tester.enterText(fields.at(0), nrc);
      await tester.ensureVisible(find.text('Send OTP'));
      await tester.tap(find.text('Send OTP'));
      await tester.pump();
      expect(controller.identifier, isNull);
      expect(find.textContaining('valid Zambian phone'), findsOneWidget);
    }
    await tester.enterText(fields.at(0), '+260971234567');
    await tester.tap(find.text('Send OTP'));
    await tester.pump();
    expect(controller.identifier, '+260971234567');
    await tester.ensureVisible(find.text('Driver'));
    await tester.tap(find.text('Driver'));
    await tester.pumpAndSettle();
    expect(find.text('Phone number or email'), findsOneWidget);
    expect(tester.widget<TextField>(fields.at(0)).controller!.text, isEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('password reset accepts a phone and rejects NRC', (tester) async {
    final controller = LoginController();
    await tester.pumpWidget(ChangeNotifierProvider<FarmerAppController>.value(
      value: controller,
      child: const MaterialApp(home: ForgotPasswordScreen()),
    ));
    await tester.enterText(find.byType(TextField), '123456/12/1');
    await tester.tap(find.text('Send Reset Code'));
    await tester.pump();
    expect(controller.identifier, isNull);
    await tester.enterText(find.byType(TextField), '0971234567');
    await tester.tap(find.text('Send Reset Code'));
    await tester.pumpAndSettle();
    expect(controller.identifier, '0971234567');
    expect(find.text('Reset Code'), findsOneWidget);
  });
}
