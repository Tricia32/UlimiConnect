import 'package:ulimi_connect/core/result.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('Result sealed class', () {
    test('Success holds a value', () {
      const result = Success(42);

      expect(result, isA<Success<int>>());
      expect(result.value, 42);
    });

    test('Failure holds an error message and optional exception', () {
      final error = Exception('network error');
      final result = Failure<int>('Something went wrong', error);

      expect(result, isA<Failure<int>>());
      expect(result.message, 'Something went wrong');
      expect(result.error, error);
    });

    test('Failure without exception defaults to null', () {
      const result = Failure<String>('oops');

      expect(result.error, isNull);
    });

    test('pattern matching with switch expression works', () {
      const Result<String> result = Success('hello');
      final msg = switch (result) {
        Success(:final value) => 'Got: $value',
        Failure(:final message) => 'Error: $message',
      };

      expect(msg, 'Got: hello');
    });

    test('pattern matching on failure branch', () {
      const Result<int> result = Failure('not found');
      final msg = switch (result) {
        Success(:final value) => 'Value: $value',
        Failure(:final message) => 'Err: $message',
      };

      expect(msg, 'Err: not found');
    });

    test('Success with null value is valid', () {
      const result = Success<String?>(null);

      expect(result.value, isNull);
      expect(result, isA<Success<String?>>());
    });

    test('Result can hold complex types', () {
      final data = {'name': 'John', 'age': 30};
      final result = Success(data);

      expect(result.value['name'], 'John');
      expect(result.value['age'], 30);
    });
  });
}
