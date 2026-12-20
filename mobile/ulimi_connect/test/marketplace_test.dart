import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';
import 'package:ulimi_connect/core/api_client.dart';
import 'package:ulimi_connect/core/farmer_app_controller.dart';
import 'package:ulimi_connect/features/marketplace/market_forms.dart';
import 'package:ulimi_connect/features/marketplace/market_screen.dart';

class MarketApi extends ApiClient {
  final List<Data> rows;
  MarketApi(this.rows);
  final posts = <String, Data>{};
  @override
  Future<ApiResponse> get(String path,
          {Map<String, String>? queryParams}) async =>
      ApiResponse(200, {'results': rows});
  @override
  Future<ApiResponse> post(String path, {Object? body}) async {
    posts[path] = body! as Data;
    return const ApiResponse(201, {});
  }
}

Future<MarketApi> start(WidgetTester t, Widget child,
    [List<Data> rows = const []]) async {
  t.view.physicalSize = const Size(340, 750);
  t.view.devicePixelRatio = 1;
  addTearDown(t.view.resetPhysicalSize);
  addTearDown(t.view.resetDevicePixelRatio);
  final api = MarketApi(rows);
  await t.pumpWidget(ChangeNotifierProvider(
      create: (_) => FarmerAppController(apiClient: api),
      child: MaterialApp(home: child)));
  await t.pumpAndSettle();
  return api;
}

Future<void> tap(WidgetTester t, Finder finder) async {
  await t.ensureVisible(finder);
  await t.pumpAndSettle();
  await t.tap(finder);
  await t.pumpAndSettle();
}

Future<void> field(WidgetTester t, String key, String value) async {
  final f = find.byKey(ValueKey(key));
  await t.ensureVisible(f);
  await t.enterText(f, value);
  await t.pumpAndSettle();
}

void main() {
  testWidgets('seller publishes a meda lot after consent', (t) async {
    final api = await start(t, const MarketScreen(board: Board.farmer));
    await tap(t, find.text('Sell produce'));
    await field(t, 'produce_name', 'Beans');
    await field(t, 'quantity', '10');
    await field(t, 'price_zmw', '125');
    await field(t, 'location_note', 'Main market');
    await tap(t, find.byType(Checkbox));
    await tap(t, find.text('Publish listing'));
    final listing = api.posts['${marketPath}listings/']!;
    expect(listing['unit'], 'MEDA');
    expect(listing['share_contact_consent'], true);
    expect(listing['meeting_lat'], isNull);
    expect(listing['available_from'], day(DateTime.now()));
  });
  testWidgets('buyer offers to pay for whole lot with delivery', (t) async {
    final api = await start(t, const MarketScreen(board: Board.buyer), [
      {
        'id': 'lot',
        'produce_name': 'Beans',
        'quantity': '10',
        'unit_display': 'meda (5 L)',
        'price_zmw': '125.00',
        'description': '',
        'expires_at': '2099-01-01',
        'available_from': day(DateTime.now()),
        'status': 'ACTIVE',
        'seller': {'name': 'Seller', 'is_verified': true}
      }
    ]);
    await tap(t, find.text('Make an offer'));
    await field(t, 'offer_price', '135');
    await tap(t, find.byType(Switch));
    await field(t, 'destination', 'Market');
    await tap(t, find.text('Send offer'));
    final data = api.posts['${marketPath}listings/lot/inquire/']!;
    expect(data['offer_price'], '135');
    expect(data['destination'], 'Market');
  });
  testWidgets('driver submits fee after confirming availability', (t) async {
    final api = await start(t, const MarketScreen(board: Board.driver), [
      {
        'id': 'load',
        'produce': 'Beans',
        'quantity': 10,
        'unit': 'meda',
        'pickup': 'Depot',
        'destination': 'Market',
        'pickup_date': day(DateTime.now())
      }
    ]);
    await tap(t, find.text('Quote for this trip'));
    await field(t, 'fee', '150');
    await tap(t, find.byType(Checkbox));
    await tap(t, find.text('Submit quote'));
    expect(api.posts['${marketPath}loads/'], {'inquiry': 'load', 'fee': '150'});
  });
  testWidgets('farmer can compare and select the higher net offer', (t) async {
    final api =
        await start(t, const MarketScreen(board: Board.farmer, offers: true), [
      for (final amount in ['1200.00', '1250.00'])
        {
          'id': amount,
          'listing_reference': 'UL-TEST',
          'listing_produce': 'Beans',
          'message': '',
          'buyer_contact': {'name': 'Trader', 'buyer_type': 'TRADER'},
          'status': 'OPEN',
          'terms': {
            'open': true,
            'gross': '1350.00',
            'unit': 'meda',
            'options': [
              {'id': 'quote', 'net': amount, 'fee': '100', 'driver': 'Driver'}
            ]
          }
        }
    ]);
    expect(t.getTopLeft(find.text('You keep K1250.00')).dy,
        lessThan(t.getTopLeft(find.text('You keep K1200.00')).dy));
    await tap(t, find.text('Accept offer').first);
    await tap(
        t,
        find
            .descendant(
                of: find.byType(AlertDialog),
                matching: find.text('Accept offer'))
            .last);
    expect(api.posts['${marketPath}inquiries/1250.00/accept/'],
        {'quote': 'quote'});
  });
  testWidgets('trader registration verifies OTP before signup', (t) async {
    final api = await start(t, const MarketForm(Task.signup));
    await field(t, 'full_name', 'Buyer');
    await field(t, 'district', 'Nchelenge');
    await field(t, 'phone_number', '0970000000');
    await field(t, 'password', 'Testing1234');
    await tap(t, find.byType(Checkbox));
    await tap(t, find.text('Send code'));
    await field(t, 'otp', '123456');
    await tap(t, find.text('Verify and register'));
    expect(api.posts.keys.toList(), [
      '/api/v1/auth/signup/otp/request/',
      '/api/v1/auth/signup/otp/verify/',
      '${marketPath}buyers/signup/'
    ]);
    expect(api.posts.values.last['buyer_type'], 'TRADER');
    expect(api.posts.values.last.containsKey('password'), false);
  });
}
