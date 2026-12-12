import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';
import 'package:ulimi_connect/core/api_client.dart';
import 'package:ulimi_connect/core/farmer_app_controller.dart';
import 'package:ulimi_connect/features/deliveries/deliveries_screen.dart';
import 'package:ulimi_connect/features/deliveries/delivery_map.dart';
import 'package:ulimi_connect/features/deliveries/trip_route.dart';

class _Trips extends ApiClient {
  int reads = 0;
  Map<String, dynamic>? saved;
  @override
  Future<ApiResponse> get(
    String path, {
    Map<String, String>? queryParams,
  }) async {
    reads++;
    return const ApiResponse(200, [
      {
        'id': 'old',
        'pickup': 'Farm',
        'destination': 'Depot',
        'quantity': 15,
        'unit': 'bags',
        'status': 'DELIVERED',
        'produce': 'Beans'
      }
    ]);
  }

  @override
  Future<ApiResponse> post(String path, {Object? body}) async {
    saved = body! as Map<String, dynamic>;
    return ApiResponse(201, {...saved!, 'id': 'new', 'status': 'REQUESTED'});
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('Demo routes use bundled road geometry', () async {
    for (final trip in sampleTrips) {
      final road = await Road.load(
          deliveryPoint(trip, 'pickup')!, deliveryPoint(trip, 'destination')!,
          sample: true);
      expect(road.points.length, greaterThan(300));
      expect(road.metres, greaterThan(18000));
      expect(road.seconds, greaterThan(0));
    }
  });
  test('Match noisy fixes without moving a vehicle onto a distant road', () {
    final r = Road([const LatLng(-15, 28), const LatLng(-15, 29)], 100, 10);
    expect(r.match(const LatLng(-15.0001, 28.5), 15).latitude, -15);
    expect(r.match(const LatLng(-15.001, 28.5), 200).latitude, -15.001);
    expect(r.match(const LatLng(-15.0001, 28.5), 3).latitude, -15.0001);
  });
  testWidgets(
      'Repeat transport submits once and shows the result without refetching',
      (t) async {
    final api = _Trips();
    await t.pumpWidget(ChangeNotifierProvider(
      create: (_) => FarmerAppController(apiClient: api),
      child: const MaterialApp(home: DeliveriesScreen()),
    ));
    await t.pumpAndSettle();
    await t.tap(find.text('Request transport'));
    await t.pumpAndSettle();
    await t.tap(find.text('Use last pickup and destination'));
    await t.enterText(find.byType(TextFormField).at(0), 'Soya');
    await t.enterText(find.byType(TextFormField).at(1), '40');
    await t.ensureVisible(find.text('Submit request'));
    await t.pumpAndSettle();
    await t.tap(find.text('Submit request'));
    await t.pumpAndSettle();
    expect(api.saved?['quantity'], '40');
    expect(api.saved?['unit'], 'kg');
    expect(api.saved?['destination'], 'Depot');
    expect(api.reads, 1);
    expect(find.text('Soya · 40 kg'), findsOneWidget);
  });
}
