import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:ulimi_connect/core/api_client.dart';
import 'package:ulimi_connect/core/farmer_app_controller.dart';
import 'package:ulimi_connect/features/deliveries/deliveries_screen.dart';
import 'package:ulimi_connect/features/deliveries/delivery_map.dart';

class _EmptyApi extends ApiClient {
  @override
  Future<ApiResponse> get(
    String path, {
    Map<String, String>? queryParams,
  }) async {
    expect(path, '/api/v1/deliveries/');
    return const ApiResponse(200, []);
  }
}

void main() {
  test('Coordinates accept decimal strings and reject invalid pairs', () {
    expect(
        deliveryPoint(
                {'pickup_lat': '-15.323456', 'pickup_lng': '28.2'}, 'pickup')
            ?.latitude,
        -15.323456);
    for (final bad in [null, 'NaN', '99', 'bad']) {
      expect(deliveryPoint({'pickup_lat': bad, 'pickup_lng': 28.2}, 'pickup'),
          isNull);
    }
  });

  testWidgets('Sample trips are selectable and can be hidden', (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      ChangeNotifierProvider(
        create: (_) => FarmerAppController(apiClient: _EmptyApi()),
        child: const MaterialApp(home: DeliveriesScreen()),
      ),
    );
    await tester.pump();
    await tester.pump();
    expect(find.text('Sample deliveries'), findsOneWidget);
    expect(find.text('© OpenStreetMap contributors'), findsOneWidget);
    expect(find.textContaining('A  Chongwe'), findsOneWidget);
    await tester.tap(find.text('Maize · 45 bags'));
    await tester.pump();
    expect(find.textContaining('A  Chisamba'), findsOneWidget);
    await tester.tap(find.text('Hide demo'));
    await tester.pumpAndSettle();
    expect(find.text('No deliveries yet.'), findsOneWidget);
    await tester.tap(find.text('Request transport'));
    await tester.pumpAndSettle();
    expect(find.text('Pin pickup on map (optional)'), findsOneWidget);
    await tester.tap(find.text('Pin pickup on map (optional)'));
    await tester.pumpAndSettle();
    await tester.tapAt(tester.getCenter(find.byType(DeliveryMap)));
    await tester.pumpAndSettle(const Duration(milliseconds: 400));
    await tester.tap(find.text('Use this location'));
    await tester.pumpAndSettle();
    expect(find.text('Edit pickup pin'), findsOneWidget);
    await tester.tap(find.byTooltip('Remove pickup pin'));
    await tester.pumpAndSettle();
    expect(find.text('Pin pickup on map (optional)'), findsOneWidget);
  });

  testWidgets('Drivers never receive sample assignments', (tester) async {
    await tester.pumpWidget(
      ChangeNotifierProvider(
        create: (_) => FarmerAppController(apiClient: _EmptyApi()),
        child: const MaterialApp(home: DriverDeliveriesScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('No deliveries yet.'), findsOneWidget);
    expect(find.byType(DeliveryMap), findsNothing);
    expect(find.text('Request transport'), findsNothing);
  });
}
