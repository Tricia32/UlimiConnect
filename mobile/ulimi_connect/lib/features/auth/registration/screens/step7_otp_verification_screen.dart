import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../../../core/theme.dart';
import '../providers/registration_provider.dart';
import 'registration_complete_screen.dart';

class Step7OtpVerificationScreen extends StatefulWidget {
  const Step7OtpVerificationScreen({super.key});

  @override
  State<Step7OtpVerificationScreen> createState() =>
      _Step7OtpVerificationScreenState();
}

class _Step7OtpVerificationScreenState
    extends State<Step7OtpVerificationScreen> {
  final List<TextEditingController> _otpControllers =
      List.generate(6, (_) => TextEditingController());
  final List<FocusNode> _otpFocusNodes =
      List.generate(6, (_) => FocusNode());

  bool _isRequestingOtp = false;
  bool _isVerifying = false;
  bool _isSubmitting = false;
  String? _otpError;
  int _resendCountdown = 10;
  bool _otpSent = false;

  @override
  void initState() {
    super.initState();
    _startResendCountdown();
    _requestOtp();
  }

  @override
  void dispose() {
    for (final c in _otpControllers) {
      c.dispose();
    }
    for (final n in _otpFocusNodes) {
      n.dispose();
    }
    super.dispose();
  }

  void _startResendCountdown() {
    Future.doWhile(() async {
      await Future.delayed(const Duration(seconds: 1));
      if (!mounted) return false;
      var continueCount = false;
      setState(() {
        if (_resendCountdown > 0) {
          _resendCountdown--;
          continueCount = true;
        }
      });
      return continueCount;
    });
  }

  Future<void> _requestOtp() async {
    final notifier = context.read<RegistrationNotifier>();
    final phone = notifier.draft.phoneNumber;
    if (phone == null) return;

    setState(() {
      _isRequestingOtp = true;
      _otpError = null;
    });

    final result = await notifier.requestOtp(phone);
    if (mounted) {
      setState(() {
        _isRequestingOtp = false;
        _otpSent = result['success'] == true;
        _resendCountdown = 10;
        _startResendCountdown();
      });
    }
  }

  String get _enteredOtp =>
      _otpControllers.map((c) => c.text).join();

  bool get _isOtpComplete => _enteredOtp.length == 6;

  Future<void> _onOtpComplete() async {
    if (!_isOtpComplete || _isVerifying) return;

    setState(() {
      _isVerifying = true;
      _otpError = null;
    });

    final notifier = context.read<RegistrationNotifier>();
    final result = await notifier.verifyOtp(
      notifier.draft.phoneNumber!,
      _enteredOtp,
    );

    if (!mounted) return;

    if (result['success'] == true) {
      // OTP verified — proceed to final submission
      await _submitRegistration();
    } else {
      setState(() {
        _isVerifying = false;
        _otpError = result['error'] as String? ?? 'Verification failed.';
      });
    }
  }

  Future<void> _submitRegistration() async {
    setState(() {
      _isSubmitting = true;
      _otpError = null;
    });

    final notifier = context.read<RegistrationNotifier>();
    final result = await notifier.submitRegistration();

    if (!mounted) return;

    if (result['success'] == true) {
      Navigator.of(context).pushReplacement(
        MaterialPageRoute(
          builder: (_) => RegistrationCompleteScreen(
            farmerId: result['farmerId'] as String,
          ),
        ),
      );
    } else {
      setState(() {
        _isSubmitting = false;
        _otpError = result['error'] as String? ?? 'Registration failed.';
      });
    }
  }

  void _onOtpDigitChanged(int index, String value) {
    if (value.length == 1 && index < 5) {
      _otpFocusNodes[index + 1].requestFocus();
    }
    if (_isOtpComplete) {
      _otpFocusNodes[5].unfocus();
      _onOtpComplete();
    }
  }

  void _onOtpDigitDeleted(int index) {
    if (index > 0 && _otpControllers[index].text.isEmpty) {
      _otpFocusNodes[index - 1].requestFocus();
    }
  }

  @override
  Widget build(BuildContext context) {
    final notifier = context.watch<RegistrationNotifier>();
    final phone = notifier.draft.phoneNumber ?? '';

    return Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const SizedBox(height: 20),
              const Text(
                'Verify your phone number',
                style: TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w800,
                  color: AgroColors.textPrimary,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 8),
              Text(
                'We sent a 6-digit code to +260$phone. '
                'Enter it below to confirm your number.',
                style: const TextStyle(
                  fontSize: 14,
                  color: AgroColors.textSecondary,
                ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 32),
              // OTP input boxes
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                children: List.generate(6, (i) => SizedBox(
                    width: 44,
                    child: TextFormField(
                      controller: _otpControllers[i],
                      focusNode: _otpFocusNodes[i],
                      keyboardType: TextInputType.number,
                      textAlign: TextAlign.center,
                      maxLength: 1,
                      style: const TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.w700,
                      ),
                      decoration: InputDecoration(
                        counterText: '',
                        border: const OutlineInputBorder(),
                        errorText: i == 0 && _otpError != null ? '' : null,
                      ),
                      inputFormatters: [
                        FilteringTextInputFormatter.digitsOnly,
                      ],
                      onChanged: (v) => _onOtpDigitChanged(i, v),
                      onFieldSubmitted: (_) {
                        if (_isOtpComplete) _onOtpComplete();
                      },
                    ),
                  ),),
              ),
              if (_otpError != null) ...[
                const SizedBox(height: 12),
                Text(
                  _otpError!,
                  style: const TextStyle(
                    color: AgroColors.error,
                    fontSize: 13,
                  ),
                  textAlign: TextAlign.center,
                ),
              ],
              const SizedBox(height: 24),
              // Resend / Change phone
              Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  if (_resendCountdown > 0)
                    Text(
                      'Resend in ${_resendCountdown}s',
                      style: const TextStyle(
                        color: AgroColors.textSecondary,
                      ),
                    )
                  else
                    TextButton(
                      onPressed: _isRequestingOtp ? null : _requestOtp,
                      child: _isRequestingOtp
                          ? const SizedBox(
                              height: 16,
                              width: 16,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Text('Resend Code'),
                    ),
                  const SizedBox(width: 16),
                  TextButton(
                    onPressed: () {
                      context.read<RegistrationNotifier>().setStep(2);
                    },
                    child: const Text('Change phone number'),
                  ),
                ],
              ),
              const Spacer(),
              // Verify / Submit button
              if (_isSubmitting)
                const Column(
                  children: [
                    CircularProgressIndicator(),
                    SizedBox(height: 12),
                    Text('Submitting registration...'),
                  ],
                )
              else
                SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: _isOtpComplete && !_isVerifying
                        ? _onOtpComplete
                        : null,
                    child: _isVerifying
                        ? const SizedBox(
                            height: 20,
                            width: 20,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              valueColor:
                                  AlwaysStoppedAnimation<Color>(Colors.white),
                            ),
                          )
                        : const Text('Verify & Submit'),
                  ),
                ),
              const SizedBox(height: 20),
            ],
          ),
        ),
      ),
    );
  }
}
