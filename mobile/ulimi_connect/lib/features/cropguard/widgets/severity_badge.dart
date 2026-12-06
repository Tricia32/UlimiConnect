/// Colour-coded severity badge for CropGuard detections.
library;
import 'package:flutter/material.dart';

class SeverityBadge extends StatelessWidget {

  const SeverityBadge({super.key, required this.severity});
  final String severity;

  @override
  Widget build(BuildContext context) {
    final config = _severityConfig(severity);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: config.backgroundColor,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: config.borderColor),
      ),
      child: Text(
        severity,
        style: TextStyle(
          color: config.textColor,
          fontSize: 12,
          fontWeight: FontWeight.bold,
        ),
      ),
    );
  }

  _SeverityConfig _severityConfig(String severity) => switch (severity.toUpperCase()) {
        'CRITICAL' => _SeverityConfig(
          backgroundColor: Colors.red.shade50,
          borderColor: Colors.red.shade700,
          textColor: Colors.red.shade900,
        ),
        'HIGH' => _SeverityConfig(
          backgroundColor: Colors.orange.shade50,
          borderColor: Colors.orange.shade700,
          textColor: Colors.orange.shade900,
        ),
        'MEDIUM' => _SeverityConfig(
          backgroundColor: Colors.amber.shade50,
          borderColor: Colors.amber.shade700,
          textColor: Colors.amber.shade900,
        ),
        _ => _SeverityConfig(
          backgroundColor: Colors.green.shade50,
          borderColor: Colors.green.shade700,
          textColor: Colors.green.shade900,
        ),
      };
}

class _SeverityConfig {

  _SeverityConfig({
    required this.backgroundColor,
    required this.borderColor,
    required this.textColor,
  });
  final Color backgroundColor;
  final Color borderColor;
  final Color textColor;
}
