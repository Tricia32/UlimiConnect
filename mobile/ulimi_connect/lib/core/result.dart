/// Dart 3 sealed class for type-safe error handling.
///
/// Use instead of returning `bool` or nullable values from operations
/// that can fail — preserves error context for the caller.
sealed class Result<T> {
  const Result();

  /// `true` when this is a [Success].
  bool get isSuccess => this is Success<T>;

  /// `true` when this is a [Failure].
  bool get isFailure => this is Failure<T>;

  /// Returns the value if [Success], otherwise `null`.
  T? get valueOrNull => switch (this) {
        Success(:final value) => value,
        Failure() => null,
      };

  /// Returns the error message if [Failure], otherwise `null`.
  String? get errorOrNull => switch (this) {
        Failure(:final message) => message,
        Success() => null,
      };

  /// Pattern-match on the result with callbacks.
  R when<R>({
    required R Function(T value) success,
    required R Function(String message, Object? error) failure,
  }) =>
      switch (this) {
        Success(:final value) => success(value),
        Failure(:final message, :final error) => failure(message, error),
      };
}

/// Operation completed successfully with [value].
final class Success<T> extends Result<T> {
  const Success(this.value);
  final T value;

  @override
  String toString() => 'Success($value)';
}

/// Operation failed with a user-facing [message] and optional [error].
final class Failure<T> extends Result<T> {
  const Failure(this.message, [this.error]);
  final String message;
  final Object? error;

  @override
  String toString() => 'Failure($message, error: $error)';
}
