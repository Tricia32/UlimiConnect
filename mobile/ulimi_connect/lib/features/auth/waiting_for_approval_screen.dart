import 'package:flutter/material.dart';

import '../../core/theme.dart';

class WaitingForApprovalScreen extends StatelessWidget {
  const WaitingForApprovalScreen({
    super.key,
    required this.onRefresh,
    required this.onSignOut,
  });

  final VoidCallback onRefresh;
  final VoidCallback onSignOut;

  @override
  Widget build(BuildContext context) => Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const UlimiLogo(size: 56),
              const SizedBox(height: 24),
              Container(
                width: 80,
                height: 80,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: AgroColors.warning.withValues(alpha: 0.15),
                ),
                child: const Icon(
                  Icons.hourglass_empty_rounded,
                  color: AgroColors.warning,
                  size: 44,
                ),
              ),
              const SizedBox(height: 24),
              const Text(
                'Awaiting Approval',
                style: TextStyle(
                  fontSize: 24,
                  fontWeight: FontWeight.w800,
                  color: AgroColors.textPrimary,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 16),
              const Text(
                'Your account is pending verification by your '
                'Camp Extension Officer.',
                style: TextStyle(
                  fontSize: 15,
                  color: AgroColors.textSecondary,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 12),
              const Text(
                'You will be able to access all features once '
                'your registration has been approved. '
                'Please check back later.',
                style: TextStyle(
                  fontSize: 14,
                  color: AgroColors.textSecondary,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 32),
              FilledButton.icon(
                onPressed: onRefresh,
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('Check Status'),
                style: FilledButton.styleFrom(
                  backgroundColor: AgroColors.primary,
                  padding: const EdgeInsets.symmetric(vertical: 16),
                ),
              ),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: onSignOut,
                icon: const Icon(Icons.logout_rounded),
                label: const Text('Sign Out'),
                style: OutlinedButton.styleFrom(
                  foregroundColor: AgroColors.textSecondary,
                  side: const BorderSide(color: AgroColors.cardBorder),
                  padding: const EdgeInsets.symmetric(vertical: 16),
                ),
              ),
            ],
          ),
        ),
      ),
    );
}
