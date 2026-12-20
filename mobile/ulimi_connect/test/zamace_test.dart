import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:ulimi_connect/core/api_client.dart';
import 'package:ulimi_connect/core/farmer_app_controller.dart';
import 'package:ulimi_connect/core/l10n/farmer_localization.dart';
import 'package:ulimi_connect/features/market/market_prices_screen.dart';

class _MarketApi extends ApiClient {
  @override
  Future<ApiResponse> get(
    String path, {
    Map<String, String>? queryParams,
  }) async {
    expect(path, '/api/v1/farmers/me/market-prices/');
    return const ApiResponse(
      200,
      {
        'exchange_prices': [
          {
            'source': 'ZAMACE',
            'commodity': 'Maize',
            'region': 'Monze',
            'grade': 'A',
            'observed_on': '2026-12-01',
            'stale': true,
            'zmw_per_tonne': '5000.0000',
            'zmw_per_50kg': '250.00',
          },
        ],
        'results': [
          {'commodity': 'Maize', 'open_market_price': 0},
          {
            'commodity': 'Wheat',
            'open_market_price': 300,
            'reference_price': 290,
          },
        ],
      },
    );
  }
}

void main() {
  testWidgets('ZAMACE quotes show separately from local market prices',
      (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          ChangeNotifierProvider(create: (_) => FarmerLocalizationController()),
          ChangeNotifierProvider(
            create: (_) => FarmerAppController(apiClient: _MarketApi()),
          ),
        ],
        child: const MaterialApp(home: MarketPricesScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Maize · Monze · Grade A'), findsOneWidget);
    expect(find.text('ZMW 250.00 / 50 kg'), findsOneWidget);
    expect(find.text('ZAMACE spot · ZMW 5000.00 / tonne'), findsOneWidget);
    expect(find.text('2026-12-01 · Over 7 days old'), findsOneWidget);
    expect(find.text('Latest price'), findsOneWidget);
    await tester.tap(find.text('Maize'));
    await tester.pumpAndSettle();
    expect(find.text('Latest price'), findsNothing);
    expect(find.text('ZMW 250.00 / 50 kg'), findsOneWidget);
  });
}
