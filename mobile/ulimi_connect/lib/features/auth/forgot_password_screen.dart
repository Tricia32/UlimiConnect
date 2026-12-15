import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/farmer_app_controller.dart';
import '../../core/theme.dart';
import 'sign_in_phone.dart';

class ForgotPasswordScreen extends StatefulWidget {
  const ForgotPasswordScreen({super.key});

  @override
  State<ForgotPasswordScreen> createState() => _ForgotPasswordScreenState();
}

class _ForgotPasswordScreenState extends State<ForgotPasswordScreen> {
  final _identifierCtrl = TextEditingController();
  final _otpCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  final _confirmCtrl = TextEditingController();

  bool _loading = false;
  bool _otpSent = false;
  String? _error;

  @override
  void dispose() {
    _identifierCtrl.dispose();
    _otpCtrl.dispose();
    _passwordCtrl.dispose();
    _confirmCtrl.dispose();
    super.dispose();
  }

  Future<void> _sendResetCode() async {
    final identifier = _identifierCtrl.text.trim();
    if (!isValidSignInPhone(identifier)) {
      setState(() => _error = 'Enter a valid Zambian phone number.');
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    final ctrl = context.read<FarmerAppController>();
    final err = await ctrl.requestPasswordReset(identifier);
    if (!mounted) return;
    if (err == null) {
      setState(() => _otpSent = true);
    } else {
      setState(() => _error = err);
    }
    setState(() => _loading = false);
  }

  Future<void> _resetPassword() async {
    final identifier = _identifierCtrl.text.trim();
    final otp = _otpCtrl.text.replaceAll(RegExp(r'\s+'), '');
    final password = _passwordCtrl.text;
    final confirm = _confirmCtrl.text;

    if (otp.length != 6) {
      setState(() => _error = 'Enter the 6-digit reset code.');
      return;
    }
    if (password.length < 8) {
      setState(() => _error = 'Password must be at least 8 characters.');
      return;
    }
    if (password != confirm) {
      setState(() => _error = 'Passwords do not match.');
      return;
    }

    setState(() {
      _loading = true;
      _error = null;
    });

    final ctrl = context.read<FarmerAppController>();
    final resetToken =
        await ctrl.verifyPasswordResetOtp(identifier, otp);
    if (!mounted) return;

    if (resetToken == null) {
      setState(() {
        _error = ctrl.lastAuthError ?? 'Invalid reset code.';
        _loading = false;
      });
      return;
    }

    final err = await ctrl.confirmPasswordReset(
      identifier,
      resetToken,
      password,
      confirm,
    );
    if (!mounted) return;

    if (err == null) {
      Navigator.of(context).popUntil((route) => route.isFirst);
    } else {
      setState(() {
        _error = err;
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(
          title: const Text('Reset Password'),
          backgroundColor: AgroColors.appBarGreen,
          foregroundColor: Colors.white,
        ),
        body: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_error != null) ...[
                Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: AgroColors.error.withValues(alpha: 0.08),
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(
                        color: AgroColors.error.withValues(alpha: 0.18)),
                  ),
                  child: Text(_error!,
                      style: const TextStyle(
                          color: AgroColors.error, fontSize: 13)),
                ),
                const SizedBox(height: 16),
              ],
              if (!_otpSent) ...[
                const Text('Phone number',
                    style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: AgroColors.textPrimary)),
                const SizedBox(height: 8),
                TextField(
                  controller: _identifierCtrl,
                  keyboardType: TextInputType.phone,
                  decoration: const InputDecoration(
                    hintText: 'Enter your registered phone number',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 24),
                SizedBox(
                  width: double.infinity,
                  height: 52,
                  child: FilledButton(
                    onPressed: _loading ? null : _sendResetCode,
                    child: _loading
                        ? const SizedBox(
                            width: 22,
                            height: 22,
                            child: CircularProgressIndicator(
                                strokeWidth: 2.5, color: Colors.white),
                          )
                        : const Text('Send Reset Code',
                            style: TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.w700)),
                  ),
                ),
              ] else ...[
                const Text('Reset Code',
                    style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: AgroColors.textPrimary)),
                const SizedBox(height: 8),
                TextField(
                  controller: _otpCtrl,
                  keyboardType: TextInputType.number,
                  maxLength: 6,
                  decoration: const InputDecoration(
                    hintText: '6-digit code',
                    border: OutlineInputBorder(),
                    counterText: '',
                  ),
                ),
                const SizedBox(height: 20),
                const Text('New Password',
                    style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: AgroColors.textPrimary)),
                const SizedBox(height: 8),
                TextField(
                  controller: _passwordCtrl,
                  obscureText: true,
                  decoration: const InputDecoration(
                    hintText: 'At least 8 characters',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 20),
                const Text('Confirm Password',
                    style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w600,
                        color: AgroColors.textPrimary)),
                const SizedBox(height: 8),
                TextField(
                  controller: _confirmCtrl,
                  obscureText: true,
                  decoration: const InputDecoration(
                    hintText: 'Re-enter new password',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 24),
                SizedBox(
                  width: double.infinity,
                  height: 52,
                  child: FilledButton(
                    onPressed: _loading ? null : _resetPassword,
                    child: _loading
                        ? const SizedBox(
                            width: 22,
                            height: 22,
                            child: CircularProgressIndicator(
                                strokeWidth: 2.5, color: Colors.white),
                          )
                        : const Text('Reset Password',
                            style: TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.w700)),
                  ),
                ),
              ],
            ],
          ),
        ),
      );
}
