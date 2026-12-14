import 'dart:async';
import 'dart:io';

import 'package:http/http.dart' as http;

import '../result.dart';
export '../result.dart';

/// ---------------------------------------------------------------------------
/// Ulimi Connect — typed exception taxonomy
/// ---------------------------------------------------------------------------
/// Every network / sync / auth failure is mapped to an [AppException] so
/// providers can surface a guaranteed user-friendly [message] while still
/// preserving the original error for diagnostics.
///
/// Use [ErrorHandler.mapException] to convert raw Dart / HTTP errors into
/// an [AppException], or [ErrorHandler.run] to wrap any async call and
/// receive a [Result<T>].
/// ---------------------------------------------------------------------------

/// Categorises the kind of failure so the UI can choose colours, icons, or
/// recovery actions (e.g. auto-retry for timeouts, log-out for 401s).
enum AppErrorType {
  network,      // SocketException, DNS failure, aeroplane mode
  timeout,      // Request exceeded our deadline
  server,       // 5xx — backend problem
  client,       // 4xx generic — bad request
  unauthorized, // 401 — token expired / not logged in
  forbidden,    // 403 — insufficient permissions
  notFound,     // 404 — resource missing
  validation,   // 400 / 422 — field-level errors from backend
  conflict,     // 409 — duplicate or conflicting state
  sync,         // Offline queue processing failure
  unknown,      // Catch-all
}

/// {@template app_exception}
/// Structured, user-friendly exception used throughout the Farmer app.
/// {@endtemplate}
class AppException implements Exception {
  const AppException._(
    this.type,
    this.message, {
    this.originalError,
    this.stackTrace,
    this.httpStatusCode,
  });

  final AppErrorType type;
  final String message;
  final Object? originalError;
  final StackTrace? stackTrace;
  final int? httpStatusCode;

  // -- factories --------------------------------------------------------------

  factory AppException.network(
    String message, {
    Object? error,
    StackTrace? stackTrace,
  }) =>
      AppException._(AppErrorType.network, message,
          originalError: error, stackTrace: stackTrace);

  factory AppException.timeout(
    String message, {
    Object? error,
    StackTrace? stackTrace,
  }) =>
      AppException._(AppErrorType.timeout, message,
          originalError: error, stackTrace: stackTrace);

  factory AppException.server(
    String message, {
    Object? error,
    StackTrace? stackTrace,
    int? statusCode,
  }) =>
      AppException._(AppErrorType.server, message,
          originalError: error, stackTrace: stackTrace, httpStatusCode: statusCode);

  factory AppException.client(
    String message, {
    Object? error,
    StackTrace? stackTrace,
    int? statusCode,
  }) =>
      AppException._(AppErrorType.client, message,
          originalError: error, stackTrace: stackTrace, httpStatusCode: statusCode);

  factory AppException.unauthorized(
    String message, {
    Object? error,
    StackTrace? stackTrace,
    int? statusCode,
  }) =>
      AppException._(AppErrorType.unauthorized, message,
          originalError: error, stackTrace: stackTrace, httpStatusCode: statusCode);

  factory AppException.forbidden(
    String message, {
    Object? error,
    StackTrace? stackTrace,
    int? statusCode,
  }) =>
      AppException._(AppErrorType.forbidden, message,
          originalError: error, stackTrace: stackTrace, httpStatusCode: statusCode);

  factory AppException.notFound(
    String message, {
    Object? error,
    StackTrace? stackTrace,
    int? statusCode,
  }) =>
      AppException._(AppErrorType.notFound, message,
          originalError: error, stackTrace: stackTrace, httpStatusCode: statusCode);

  factory AppException.validation(
    String message, {
    Object? error,
    StackTrace? stackTrace,
    int? statusCode,
  }) =>
      AppException._(AppErrorType.validation, message,
          originalError: error, stackTrace: stackTrace, httpStatusCode: statusCode);

  factory AppException.conflict(
    String message, {
    Object? error,
    StackTrace? stackTrace,
    int? statusCode,
  }) =>
      AppException._(AppErrorType.conflict, message,
          originalError: error, stackTrace: stackTrace, httpStatusCode: statusCode);

  factory AppException.sync(
    String message, {
    Object? error,
    StackTrace? stackTrace,
  }) =>
      AppException._(AppErrorType.sync, message,
          originalError: error, stackTrace: stackTrace);

  factory AppException.unknown(
    String message, {
    Object? error,
    StackTrace? stackTrace,
  }) =>
      AppException._(AppErrorType.unknown, message,
          originalError: error, stackTrace: stackTrace);

  bool get isRetryable => switch (type) {
        AppErrorType.network || AppErrorType.timeout || AppErrorType.server => true,
        _ => false,
      };

  @override
  String toString() =>
      'AppException($type, status=$httpStatusCode): $message';
}

/// ---------------------------------------------------------------------------
/// ErrorHandler — centralised exception → user-friendly message mapping
/// ---------------------------------------------------------------------------
class ErrorHandler {
  ErrorHandler._();

  /// Wraps any async [operation] and returns a [Result<T>].
  ///
  /// Network errors, timeouts, and HTTP failures are all normalised into
  /// [AppException] instances with human-readable messages.
  static Future<Result<T>> run<T>(Future<T> Function() operation) async {
    try {
      final value = await operation();
      return Success(value);
    } on AppException catch (e) {
      return Failure(e.message, e);
    } catch (e, st) {
      final mapped = mapException(e, st);
      return Failure(mapped.message, mapped);
    }
  }

  /// Converts a raw Dart / HTTP exception into an [AppException] with a
  /// guaranteed user-friendly message.
  static AppException mapException(Object error, [StackTrace? stackTrace]) {
    if (error is AppException) return error;

    // Network layer ----------------------------------------------------------
    if (error is SocketException) {
      return AppException.network(
        'Cannot reach the server. Please check your connection and try again.',
        error: error,
        stackTrace: stackTrace,
      );
    }

    if (error is http.ClientException) {
      return AppException.network(
        'Unable to reach the server. Please check your connection.',
        error: error,
        stackTrace: stackTrace,
      );
    }

    if (error is TimeoutException ||
        (error is String && error.contains('Timeout'))) {
      return AppException.timeout(
        'The request took too long. Please try again when your connection is better.',
        error: error,
        stackTrace: stackTrace,
      );
    }

    if (error is FormatException || error is TypeError) {
      return AppException.server(
        'Received unexpected data from the server. Please try again later.',
        error: error,
        stackTrace: stackTrace,
      );
    }

    if (error is HandshakeException || error is CertificateException) {
      return AppException.network(
        'Secure connection failed. Please check your network or try again later.',
        error: error,
        stackTrace: stackTrace,
      );
    }

    // Fall back ----------------------------------------------------------------
    return AppException.unknown(
      'Something went wrong. Please try again.',
      error: error,
      stackTrace: stackTrace,
    );
  }

  /// Parses an HTTP error response body and extracts the most useful
  /// user-facing message.
  static String parseHttpErrorBody(dynamic body, {int? statusCode}) {
    if (body is Map<String, dynamic>) {
      // Ulimi Connect normalized error envelope:
      // { "error": { "code": "...", "message": "...", "details": ..., "request_id": "..." } }
      final nestedError = body['error'];
      if (nestedError is Map<String, dynamic>) {
        final details = nestedError['details'];
        if (details is Map<String, dynamic> && details.isNotEmpty) {
          if (details['raw'] is List && (details['raw'] as List).isNotEmpty) {
            return (details['raw'] as List).first.toString();
          }
          if (details['non_field_errors'] is List &&
              (details['non_field_errors'] as List).isNotEmpty) {
            return (details['non_field_errors'] as List).first.toString();
          }
          final detailText = _flattenFieldErrors(details);
          if (detailText.isNotEmpty) {
            return detailText;
          }
        }
        final nestedMsg = nestedError['message']?.toString().trim() ?? '';
        final code = nestedError['code']?.toString() ?? '';
        if (code == 'INTERNAL_SERVER_ERROR' ||
            (statusCode != null && statusCode >= 500)) {
          return 'Server error while processing your request. Please try again.';
        }
        if (nestedMsg.isNotEmpty) {
          return nestedMsg;
        }
      } else if (nestedError is String && nestedError.trim().isNotEmpty) {
        return nestedError.trim();
      }

      // DRF standard error shapes
      if (body['detail'] is String && (body['detail'] as String).isNotEmpty) {
        return body['detail'] as String;
      }
      if (body['message'] is String && (body['message'] as String).isNotEmpty) {
        return body['message'] as String;
      }
      if (body['non_field_errors'] is List && (body['non_field_errors'] as List).isNotEmpty) {
        return (body['non_field_errors'] as List).first.toString();
      }
      // Flatten field errors: { "phone_number": ["This field is required."] }
      final text = _flattenFieldErrors(body);
      if (text.isNotEmpty) return text;
    }
    if (body is String && body.isNotEmpty) {
      return body;
    }
    if (statusCode != null && statusCode >= 500) {
      return 'Server error while processing your request. Please try again.';
    }
    return 'Request failed${statusCode != null ? ' (error $statusCode)' : ''}.';
  }

  static String _flattenFieldErrors(Map<String, dynamic> map) {
    final buffer = StringBuffer();
    for (final entry in map.entries) {
      final label = entry.key.replaceAll('_', ' ');
      if (entry.value is List) {
        for (final item in entry.value as List) {
          buffer.writeln(
            entry.key == 'non_field_errors' || entry.key == 'raw'
                ? '$item'
                : '$label: $item',
          );
        }
      } else if (entry.value is String && (entry.value as String).isNotEmpty) {
        buffer.writeln('$label: ${entry.value}');
      }
    }
    return buffer.toString().trim();
  }

  /// Maps an HTTP status code + response body to the appropriate
  /// [AppException] subtype.
  static AppException fromHttpResponse(
    int statusCode,
    dynamic body, {
    StackTrace? stackTrace,
    Object? originalError,
  }) {
    final message = parseHttpErrorBody(body, statusCode: statusCode);
    return switch (statusCode) {
      400 => AppException.validation(message,
          error: originalError, stackTrace: stackTrace, statusCode: statusCode),
      401 => AppException.unauthorized(
          'Your session has expired. Please log in again.',
          error: originalError,
          stackTrace: stackTrace,
          statusCode: statusCode),
      403 => AppException.forbidden(
          'You do not have permission to perform this action.',
          error: originalError,
          stackTrace: stackTrace,
          statusCode: statusCode),
      404 => AppException.notFound(
          'The requested information could not be found.',
          error: originalError,
          stackTrace: stackTrace,
          statusCode: statusCode),
      409 => AppException.conflict(message,
          error: originalError, stackTrace: stackTrace, statusCode: statusCode),
      >= 500 && < 600 => AppException.server(
          'Server error. Please try again later.',
          error: originalError,
          stackTrace: stackTrace,
          statusCode: statusCode),
      _ => AppException.client(message,
          error: originalError, stackTrace: stackTrace, statusCode: statusCode),
    };
  }
}
