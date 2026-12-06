import 'package:flutter/material.dart';

import '../theme.dart';
import 'app_exception.dart';

/// ---------------------------------------------------------------------------
/// Ulimi Connect — reusable error UI widgets
/// ---------------------------------------------------------------------------
/// These widgets consume [AppException] or plain [String] messages and render
/// them in a consistent, on-brand style.  All colours come from [AgroColors].
/// ---------------------------------------------------------------------------

/// Displays a full-screen error state with an icon, message, and optional
/// retry button.  Use inside a [Scaffold] body when a page fails to load.
class ErrorBanner extends StatelessWidget {
  const ErrorBanner({
    super.key,
    this.exception,
    this.message,
    this.onRetry,
    this.retryLabel = 'Try Again',
  }) : assert(exception != null || message != null,
            'Provide either exception or message');

  final AppException? exception;
  final String? message;
  final VoidCallback? onRetry;
  final String retryLabel;

  String get _message => message ?? exception!.message;

  IconData get _icon => switch (exception?.type) {
        AppErrorType.network || AppErrorType.timeout => Icons.wifi_off_rounded,
        AppErrorType.unauthorized => Icons.lock_outline_rounded,
        AppErrorType.forbidden => Icons.block_rounded,
        AppErrorType.notFound => Icons.search_off_rounded,
        AppErrorType.validation => Icons.error_outline_rounded,
        AppErrorType.server => Icons.cloud_off_rounded,
        _ => Icons.error_outline_rounded,
      };

  Color get _color => switch (exception?.type) {
        AppErrorType.network || AppErrorType.timeout => AgroColors.warning,
        AppErrorType.unauthorized || AppErrorType.forbidden => AgroColors.error,
        AppErrorType.server => AgroColors.error,
        _ => AgroColors.error,
      };

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(_icon, size: 56, color: _color.withValues(alpha: 0.8)),
            const SizedBox(height: 20),
            Text(
              _message,
              textAlign: TextAlign.center,
              style: const TextStyle(
                fontSize: 16,
                height: 1.5,
                color: AgroColors.textPrimary,
                fontWeight: FontWeight.w500,
              ),
            ),
            if (exception?.isRetryable ?? onRetry != null) ...[
              const SizedBox(height: 24),
              FilledButton.icon(
                onPressed: onRetry,
                icon: const Icon(Icons.refresh_rounded, size: 18),
                label: Text(retryLabel),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// A compact inline error row for use inside forms, cards, or lists.
/// Does not take up much vertical space.
class InlineError extends StatelessWidget {
  const InlineError({
    super.key,
    required this.message,
    this.padding = const EdgeInsets.symmetric(vertical: 8),
  });

  final String message;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: padding,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(Icons.error_outline_rounded,
              size: 18, color: AgroColors.error),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              message,
              style: const TextStyle(
                color: AgroColors.error,
                fontSize: 13,
                height: 1.4,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Shows a transient [SnackBar] with an error message and optional retry.
/// Call from anywhere you have a [BuildContext]:
///
/// ```dart
/// ErrorSnackBar.show(context, exception: e, onRetry: _loadData);
/// ```
class ErrorSnackBar {
  ErrorSnackBar._();

  static void show(
    BuildContext context, {
    AppException? exception,
    String? message,
    VoidCallback? onRetry,
    Duration duration = const Duration(seconds: 6),
  }) {
    final text = message ?? exception?.message ?? 'Something went wrong.';
    final isRetryable = exception?.isRetryable ?? onRetry != null;

    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Row(
          children: [
            const Icon(Icons.error_outline_rounded,
                color: Colors.white, size: 20),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                text,
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 14,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ),
          ],
        ),
        backgroundColor: AgroColors.error,
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        margin: const EdgeInsets.all(16),
        duration: duration,
        action: isRetryable && onRetry != null
            ? SnackBarAction(
                label: 'RETRY',
                textColor: AgroColors.goldenLight,
                onPressed: onRetry,
              )
            : null,
      ),
    );
  }
}

/// AMaterial-styled retry button that can be placed inline next to error text.
class RetryButton extends StatelessWidget {
  const RetryButton({
    super.key,
    required this.onPressed,
    this.label = 'Try Again',
  });

  final VoidCallback onPressed;
  final String label;

  @override
  Widget build(BuildContext context) {
    return OutlinedButton.icon(
      onPressed: onPressed,
      icon: const Icon(Icons.refresh_rounded, size: 16),
      label: Text(label),
      style: OutlinedButton.styleFrom(
        foregroundColor: AgroColors.primary,
        side: const BorderSide(color: AgroColors.primary),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
        textStyle: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
      ),
    );
  }
}
