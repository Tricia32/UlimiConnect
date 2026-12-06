import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../../farmer_login_screen.dart';
import '../providers/registration_provider.dart';

class RegistrationCompleteScreen extends StatelessWidget {
  const RegistrationCompleteScreen({super.key, required this.farmerId});

  final String farmerId;

  void _copyFarmerId(BuildContext context) {
    Clipboard.setData(ClipboardData(text: farmerId));
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text('Farmer ID copied to clipboard.'),
        backgroundColor: AgroColors.success,
      ),
    );
  }

  void _goToLogin(BuildContext context) {
    context.read<RegistrationNotifier>().reset();
    Navigator.of(context).pushAndRemoveUntil(
      MaterialPageRoute(
        builder: (_) => FarmerLoginScreen(
          onAuthenticated: () {},
        ),
      ),
      (route) => false,
    );
  }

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
              // Logo
              const UlimiLogo(size: 56),
              const SizedBox(height: 16),
              // Animated checkmark
              TweenAnimationBuilder<double>(
                tween: Tween(begin: 0, end: 1),
                duration: const Duration(milliseconds: 800),
                builder: (context, value, child) => Transform.scale(
                    scale: value,
                    child: child,
                  ),
                child: Container(
                  width: 80,
                  height: 80,
                  decoration: const BoxDecoration(
                    shape: BoxShape.circle,
                    color: AgroColors.success,
                  ),
                  child: const Icon(
                    Icons.check_rounded,
                    color: Colors.white,
                    size: 48,
                  ),
                ),
              ),
              const SizedBox(height: 24),
              const Text(
                'Registration Submitted!',
                style: TextStyle(
                  fontSize: 24,
                  fontWeight: FontWeight.w800,
                  color: AgroColors.textPrimary,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 16),
              const Text(
                'Your details have been submitted successfully. '
                'Your Camp Extension Officer will verify your registration '
                'before your account is fully activated.',
                style: TextStyle(
                  fontSize: 15,
                  color: AgroColors.textSecondary,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 12),
              const Text(
                'Please wait for your Camp Extension Officer to approve '
                'your registration. You will be able to sign in once your '
                'account has been activated.',
                style: TextStyle(
                  fontSize: 14,
                  color: AgroColors.textSecondary,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 24),
              // Farmer ID card
              Container(
                padding: const EdgeInsets.all(16),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: AgroColors.cardBorder),
                ),
                child: Column(
                  children: [
                    const Text(
                      'Your Farmer ID',
                      style: TextStyle(
                        fontSize: 13,
                        color: AgroColors.textSecondary,
                      ),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      farmerId,
                      style: const TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w700,
                        fontFamily: 'monospace',
                      ),
                    ),
                    const SizedBox(height: 8),
                    TextButton.icon(
                      onPressed: () => _copyFarmerId(context),
                      icon: const Icon(Icons.copy_rounded, size: 16),
                      label: const Text('Copy'),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 32),
              FilledButton.icon(
                onPressed: () => _goToLogin(context),
                icon: const Icon(Icons.login_rounded),
                label: const Text('Done'),
                style: FilledButton.styleFrom(
                  padding: const EdgeInsets.symmetric(vertical: 16),
                ),
              ),
            ],
          ),
        ),
      ),
    );
}
