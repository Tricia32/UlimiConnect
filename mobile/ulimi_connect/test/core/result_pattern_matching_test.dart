import 'package:ulimi_connect/core/result.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('Result<T>', () {
    test('Success.value returns the wrapped value', () {
      const result = Success<int>(42);
      expect(result.value, 42);
    });

    test('Failure.error returns the wrapped error', () {
      const result = Failure<int>('oops');
      expect(result.message, 'oops');
    });

    test('when() routes to correct callback for Success', () {
      const result = Success<String>('hello');
      final output = result.when(
        success: (value) => value.toUpperCase(),
        failure: (message, error) => 'FAIL',
      );
      expect(output, 'HELLO');
    });

    test('when() routes to correct callback for Failure', () {
      const result = Failure<String>('bad request');
      final output = result.when(
        success: (value) => 'OK',
        failure: (message, error) => message.toUpperCase(),
      );
      expect(output, 'BAD REQUEST');
    });

    test('valueOrNull returns value for Success', () {
      const result = Success<int>(100);
      expect(result.valueOrNull, 100);
    });

    test('valueOrNull returns null for Failure', () {
      const result = Failure<int>('err');
      expect(result.valueOrNull, isNull);
    });

    test('errorOrNull returns null for Success', () {
      const result = Success<int>(1);
      expect(result.errorOrNull, isNull);
    });

    test('errorOrNull returns error for Failure', () {
      const result = Failure<int>('err');
      expect(result.errorOrNull, 'err');
    });

    test('pattern matching with switch works for Success', () {
      const Result<int> result = Success(42);
      final label = switch (result) {
        Success<int>(value: final v) => 'Got $v',
        Failure<int>(message: final m) => 'Error: $m',
      };
      expect(label, 'Got 42');
    });

    test('pattern matching with switch works for Failure', () {
      const Result<int> result = Failure('timeout');
      final label = switch (result) {
        Success<int>(value: final v) => 'Got $v',
        Failure<int>(message: final m) => 'Error: $m',
      };
      expect(label, 'Error: timeout');
    });
  });
}
