import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';

class Step2OtpScreen extends StatefulWidget {
  const Step2OtpScreen({super.key});

  @override
  State<Step2OtpScreen> createState() => _Step2OtpScreenState();
}

class _Step2OtpScreenState extends State<Step2OtpScreen> {
  final _otpCtrls = List.generate(6, (_) => TextEditingController());
  final _focusNodes = List.generate(6, (_) => FocusNode());
  bool _sending = true;
  bool _verifying = false;
  String? _error;
  bool _sent = false;
  int _cooldown = 0;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _sendOtp();
  }

  @override
  void dispose() {
    _timer?.cancel();
    for (final c in _otpCtrls) {
      c.dispose();
    }
    for (final f in _focusNodes) {
      f.dispose();
    }
    super.dispose();
  }

  Future<void> _sendOtp() async {
    setState(() {
      _sending = true;
      _error = null;
    });
    final notifier = context.read<RegistrationNotifier>();
    final result = await notifier.requestOtp(notifier.draft.phoneNumber!);
    if (!mounted) return;
    final success = result['success'] == true;
    setState(() {
      _sending = false;
      _sent = success;
      if (!success) _error = result['error']?.toString() ?? 'Could not send verification code.';
    });
    if (success) {
      _startCooldown();
    }
  }

  void _startCooldown() {
    _cooldown = 10;
    _timer?.cancel();
    _timer = Timer.periodic(const Duration(seconds: 1), (t) {
      if (!mounted) {
        t.cancel();
        return;
      }
      setState(() {
        if (_cooldown > 0) {
          _cooldown--;
        } else {
          t.cancel();
        }
      });
    });
  }

  String _getOtp() => _otpCtrls.map((c) => c.text).join();

  Future<void> _verify() async {
    final otp = _getOtp();
    if (otp.length != 6) return;
    if (!_sent) {
      await _sendOtp();
      if (!mounted || !_sent) return;
    }

    setState(() {
      _verifying = true;
      _error = null;
    });

    final notifier = context.read<RegistrationNotifier>();
    final result = await notifier.verifyOtp(notifier.draft.phoneNumber!, otp);

    if (!mounted) return;
    setState(() => _verifying = false);
    if (result['success'] == true) {
      notifier.setStep(3);
    } else {
      setState(() => _error = result['error']?.toString() ?? 'Verification failed.');
      for (final c in _otpCtrls) {
        c.clear();
      }
      _focusNodes[0].requestFocus();
    }
  }

  void _onChanged(int index, String value) {
    if (value.isNotEmpty && index < 5) {
      _focusNodes[index + 1].requestFocus();
    }
    if (_getOtp().length == 6) {
      _verify();
    }
  }

  @override
  Widget build(BuildContext context) {
    final notifier = context.watch<RegistrationNotifier>();
    final phone = notifier.draft.phoneNumber ?? '';

    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        children: [
          const SizedBox(height: 16),
          Container(
            width: 64,
            height: 64,
            decoration: const BoxDecoration(
              color: AgroColors.primaryLight,
              shape: BoxShape.circle,
            ),
            child: const Icon(Icons.sms_rounded,
                color: AgroColors.primary, size: 32,),
          ),
          const SizedBox(height: 20),
          const Text(
            'Verify your phone',
            style: TextStyle(
              fontSize: 22,
              fontWeight: FontWeight.w800,
              color: AgroColors.textPrimary,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            'Enter the 6-digit code sent to $phone',
            textAlign: TextAlign.center,
            style:
                const TextStyle(fontSize: 14, color: AgroColors.textSecondary),
          ),
          const SizedBox(height: 32),

          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: List.generate(6, (i) => Flexible(
              child: Container(
                constraints: const BoxConstraints(maxWidth: 48),
                height: 56,
                margin: const EdgeInsets.symmetric(horizontal: 3),
                child: TextField(
                  controller: _otpCtrls[i],
                  focusNode: _focusNodes[i],
                  textAlign: TextAlign.center,
                  keyboardType: TextInputType.number,
                  maxLength: 1,
                  onChanged: (v) => _onChanged(i, v),
                  style: const TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.w700,
                  ),
                  decoration: InputDecoration(
                    counterText: '',
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(12),
                    ),
                    contentPadding: EdgeInsets.zero,
                  ),
                ),
              ),
            ),
            ),
          ),
          const SizedBox(height: 24),

          if (_verifying)
            const CircularProgressIndicator()
          else if (_error != null) ...[
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: AgroColors.error.withValues(alpha: 0.08),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(_error!,
                  style:
                      const TextStyle(color: AgroColors.error, fontSize: 13),),
            ),
            const SizedBox(height: 12),
          ],

          if (!_sent && !_sending)
            FilledButton(
              onPressed: _sendOtp,
              child: const Text('Resend Code'),
            )
          else if (_cooldown > 0)
            Text(
              'Resend in ${_cooldown}s',
              style:
                  const TextStyle(fontSize: 13, color: AgroColors.textSecondary),
            )
          else if (_sent)
            TextButton(
              onPressed: _sendOtp,
              child: const Text('Resend Code'),
            ),
        ],
      ),
    );
  }
}
