import 'dart:convert';

import 'package:ulimi_connect/core/secure_local_store.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

class MockFlutterSecureStorage extends Mock implements FlutterSecureStorage {}

void main() {
  late MockFlutterSecureStorage mockSecure;
  late SecureLocalStore store;

  setUp(() {
    mockSecure = MockFlutterSecureStorage();
    store = SecureLocalStore(secureStorage: mockSecure);
  });

  group('SecureLocalStore', () {
    group('session management', () {
      test('loadSession returns null when no data stored', () async {
        when(() => mockSecure.read(key: 'farmer_auth_session'))
            .thenAnswer((_) async => null);

        final session = await store.loadSession();

        expect(session, isNull);
      });

      test('loadSession returns decoded map', () async {
        final sessionData = {
          'access': 'jwt-token',
          'refresh': 'refresh-token',
        };
        when(() => mockSecure.read(key: 'farmer_auth_session'))
            .thenAnswer((_) async => jsonEncode(sessionData));

        final session = await store.loadSession();

        expect(session, isNotNull);
        expect(session!['access'], 'jwt-token');
        expect(session['refresh'], 'refresh-token');
      });

      test('loadSession returns null for empty string', () async {
        when(() => mockSecure.read(key: 'farmer_auth_session'))
            .thenAnswer((_) async => '');

        final session = await store.loadSession();

        expect(session, isNull);
      });

      test('loadSession returns null on exception', () async {
        when(() => mockSecure.read(key: 'farmer_auth_session'))
            .thenThrow(Exception('keychain error'));

        final session = await store.loadSession();

        expect(session, isNull);
      });

      test('saveSession writes encoded JSON', () async {
        when(() => mockSecure.write(
              key: any(named: 'key'),
              value: any(named: 'value'),
            ),).thenAnswer((_) async {});

        final data = {'access': 'token', 'refresh': 'ref'};
        await store.saveSession(data);

        verify(() => mockSecure.write(
              key: 'farmer_auth_session',
              value: jsonEncode(data),
            ),).called(1);
      });

      test('clearSession deletes the key', () async {
        when(() => mockSecure.delete(key: 'farmer_auth_session'))
            .thenAnswer((_) async {});

        await store.clearSession();

        verify(() => mockSecure.delete(key: 'farmer_auth_session')).called(1);
      });

      test('clearSession handles exceptions gracefully', () async {
        when(() => mockSecure.delete(key: 'farmer_auth_session'))
            .thenThrow(Exception('delete error'));

        // Should not throw
        await store.clearSession();
      });
    });

    group('_decodeMap edge cases', () {
      test('returns null for invalid JSON in session', () async {
        when(() => mockSecure.read(key: 'farmer_auth_session'))
            .thenAnswer((_) async => 'not-valid-json{{{');

        final session = await store.loadSession();

        expect(session, isNull);
      });

      test('returns null for JSON array instead of map', () async {
        when(() => mockSecure.read(key: 'farmer_auth_session'))
            .thenAnswer((_) async => '[1, 2, 3]');

        final session = await store.loadSession();

        expect(session, isNull);
      });
    });
  });
}
