import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';

class Step0PhonePasswordScreen extends StatefulWidget {
  const Step0PhonePasswordScreen({super.key});

  @override
  State<Step0PhonePasswordScreen> createState() =>
      _Step0PhonePasswordScreenState();
}

class _Step0PhonePasswordScreenState extends State<Step0PhonePasswordScreen> {
  final _phoneCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  final _confirmCtrl = TextEditingController();
  bool _obscure = true;
  bool _obscureConfirm = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    final draft = context.read<RegistrationNotifier>().draft;
    _phoneCtrl.text = draft.phoneNumber?.replaceAll('+260', '') ?? '';
    _passwordCtrl.text = draft.password ?? '';
  }

  @override
  void dispose() {
    _phoneCtrl.dispose();
    _passwordCtrl.dispose();
    _confirmCtrl.dispose();
    super.dispose();
  }

  void _saveAndAdvance() {
    final phone = _phoneCtrl.text.trim();
    final password = _passwordCtrl.text;
    final confirm = _confirmCtrl.text;

    if (phone.isEmpty) {
      setState(() => _error = 'Phone number is required.');
      return;
    }
    if (password.length < 8) {
      setState(() => _error = 'Password must be at least 8 characters.');
      return;
    }
    if (!password.contains(RegExp('[a-zA-Z]')) ||
        !password.contains(RegExp('[0-9]'))) {
      setState(() => _error = 'Password must contain both letters and numbers.');
      return;
    }
    if (password != confirm) {
      setState(() => _error = 'Passwords do not match.');
      return;
    }

    setState(() => _error = null);
    context.read<RegistrationNotifier>().updatePhonePassword(
          phoneNumber: '+260$phone',
          password: password,
        );
    context.read<RegistrationNotifier>().setStep(2);
  }

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Create your account',
              style: TextStyle(
                fontSize: 24,
                fontWeight: FontWeight.w800,
                color: AgroColors.textPrimary,
              ),
            ),
            const SizedBox(height: 8),
            const Text(
              'Enter your phone number and choose a password.',
              style: TextStyle(fontSize: 14, color: AgroColors.textSecondary),
            ),
            const SizedBox(height: 24),

            TextField(
              controller: _phoneCtrl,
              keyboardType: TextInputType.phone,
              decoration: InputDecoration(
                labelText: 'Phone Number',
                prefixText: '+260 ',
                hintText: '97 123 4567',
                prefixStyle:
                    const TextStyle(color: AgroColors.textPrimary, fontSize: 16),
                border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(12),),
                contentPadding:
                    const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
              ),
            ),
            const SizedBox(height: 16),

            TextField(
              controller: _passwordCtrl,
              obscureText: _obscure,
              decoration: InputDecoration(
                labelText: 'Password',
                hintText: 'At least 8 characters',
                suffixIcon: IconButton(
                  icon: Icon(_obscure
                      ? Icons.visibility_off_rounded
                      : Icons.visibility_rounded,),
                  onPressed: () => setState(() => _obscure = !_obscure),
                ),
                border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(12),),
                contentPadding:
                    const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
              ),
            ),
            const SizedBox(height: 16),

            TextField(
              controller: _confirmCtrl,
              obscureText: _obscureConfirm,
              decoration: InputDecoration(
                labelText: 'Confirm Password',
                suffixIcon: IconButton(
                  icon: Icon(_obscureConfirm
                      ? Icons.visibility_off_rounded
                      : Icons.visibility_rounded,),
                  onPressed: () =>
                      setState(() => _obscureConfirm = !_obscureConfirm),
                ),
                border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(12),),
                contentPadding:
                    const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
              ),
            ),
            const SizedBox(height: 8),
            const Text(
              'Must have at least 8 characters with letters and numbers.',
              style: TextStyle(fontSize: 11, color: AgroColors.textSecondary),
            ),

            if (_error != null) ...[
              const SizedBox(height: 12),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: AgroColors.error.withValues(alpha: 0.08),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Row(
                  children: [
                    const Icon(Icons.error_outline,
                        color: AgroColors.error, size: 18,),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(_error!,
                          style: const TextStyle(
                              color: AgroColors.error, fontSize: 13,),),
                    ),
                  ],
                ),
              ),
            ],

            const SizedBox(height: 24),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                onPressed: _saveAndAdvance,
                style: FilledButton.styleFrom(
                  backgroundColor: AgroColors.primary,
                  padding: const EdgeInsets.symmetric(vertical: 14),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12),),
                ),
                child: const Text('Continue',
                    style: TextStyle(
                        fontWeight: FontWeight.w700, fontSize: 15,),),
              ),
            ),
          ],
        ),
      );
}
