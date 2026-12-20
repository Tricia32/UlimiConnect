import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../core/api_url_service.dart';
import '../../core/biometric_service.dart';
import '../../core/config/app_config.dart';
import '../../core/farmer_app_controller.dart';
import '../../core/l10n/farmer_localization.dart';
import '../../core/theme.dart';
import '../marketplace/market_forms.dart';
import 'forgot_password_screen.dart';
import 'sign_in_phone.dart';
import 'registration/providers/registration_provider.dart';
import 'registration/screens/registration_wrapper_screen.dart';

/// Farmer Login Screen — Phone/password → OTP confirmation.
class FarmerLoginScreen extends StatefulWidget {
  const FarmerLoginScreen({super.key, required this.onAuthenticated});
  final VoidCallback onAuthenticated;

  @override
  State<FarmerLoginScreen> createState() => _FarmerLoginScreenState();
}

class _FarmerLoginScreenState extends State<FarmerLoginScreen> {
  final _identifierCtrl = TextEditingController();
  final _passwordCtrl = TextEditingController();
  final _otpCtrl = TextEditingController();
  final _otpFocusNode = FocusNode();
  bool _otpSent = false;
  String _portal = 'farmer';
  bool get _driverLogin => _portal == 'driver';
  bool get _buyerLogin => _portal == 'buyer';
  bool _obscurePassword = true;
  String? _error;
  bool _biometricAvailable = false;
  String _biometricType = 'Biometric';
  IconData _biometricIcon = Icons.fingerprint_rounded;
  int _resendCountdown = 10;
  StreamSubscription<int>? _resendSub;

  @override
  void initState() {
    super.initState();
    _checkBiometric();
  }

  Future<void> _checkBiometric() async {
    try {
      final biometric = BiometricService();
      // Check if hardware supports biometrics at all
      final supported = await biometric.isDeviceSupported();
      final canAuth = await biometric.canAuthenticate();
      
      if (supported || canAuth) {
        final types = await biometric.getAvailableBiometrics();
        final typeName = biometric.getBiometricTypeName(types);
        final icon = types.isNotEmpty ? types.first.icon : Icons.fingerprint_rounded;
        
        if (mounted) {
          setState(() {
            _biometricAvailable = true;
            _biometricType = typeName;
            _biometricIcon = icon;
          });
          debugPrint('[Login] Biometric available: $_biometricType');
        }
      }
    } catch (e) {
      debugPrint('[Login] Error checking biometrics: $e');
    }
  }

  Future<void> _loginWithBiometric() async {
    final biometric = BiometricService();
    
    // Check if biometric login was previously enabled in settings
    final enabled = await biometric.isBiometricEnabled();
    if (!enabled) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Please sign in with your phone number and password first, then enable $_biometricType login in Settings.'),
          backgroundColor: AgroColors.primary,
        ),
      );
      return;
    }

    final authenticated = await biometric.authenticate(
      reason: 'Authenticate to access your Ulimi Connect account',
    );

    if (authenticated) {
      if (!mounted) return;
      // Biometric authentication successful
      // Load the profile and proceed
      final ctrl = context.read<FarmerAppController>();
      await ctrl.loadProfile();
      
      if (mounted) {
        widget.onAuthenticated();
      }
    }
  }

  @override
  void dispose() {
    _resendSub?.cancel();
    _identifierCtrl.dispose();
    _passwordCtrl.dispose();
    _otpCtrl.dispose();
    _otpFocusNode.dispose();
    super.dispose();
  }

  String get _normalizedIdentifier =>
      _identifierCtrl.text.trim().replaceAll(RegExp(r'\s+'), '');

  void _startResendCountdown() {
    _resendSub?.cancel();
    setState(() => _resendCountdown = 10);
    _resendSub = Stream.periodic(const Duration(seconds: 1), (i) => 10 - i - 1)
        .take(60)
        .listen((remaining) {
      if (mounted) setState(() => _resendCountdown = remaining);
    });
  }

  Future<void> _requestOtp() async {
    final localization = context.read<FarmerLocalizationController>();
    final identifier = _identifierCtrl.text.trim();
    final password = _passwordCtrl.text;

    if ((!_driverLogin && !isValidSignInPhone(identifier)) || (_driverLogin && identifier.isEmpty)) {
      setState(() => _error = _driverLogin ? localization.t('login.driverIdentifierRequired') : localization.t('login.invalidPhone'));
      return;
    }
    if (password.trim().isEmpty) {
      setState(() => _error = localization.t('login.invalidPassword'));
      return;
    }

    setState(() => _error = null);
    final ctrl = context.read<FarmerAppController>();
    final ok = await ctrl.requestOtp(
      identifier: _normalizedIdentifier,
      password: password,
    );
    if (!mounted) return;
    if (ok) {
      setState(() => _otpSent = true);
      _startResendCountdown();
    } else {
      setState(() => _error = ctrl.lastAuthError ?? localization.t('login.otpFailed'));
    }
  }

  Future<void> _verifyOtp() async {
    final localization = context.read<FarmerLocalizationController>();
    if (_otpCtrl.text.replaceAll(' ', '').length != 6) {
      setState(() => _error = localization.t('login.otpHint'));
      return;
    }
    setState(() => _error = null);
    final ctrl = context.read<FarmerAppController>();
    final ok = await ctrl.verifyOtp(
      identifier: _normalizedIdentifier,
      otp: _otpCtrl.text,
    );
    if (!mounted) return;
    if (ok) {
      // If password change is required the _AppGate will automatically
      // switch to the ChangePasswordScreen — don't call onAuthenticated yet.
      if (!ctrl.mustChangePassword) {
        widget.onAuthenticated();
      }
    } else {
      setState(() => _error = ctrl.lastAuthError ?? localization.t('login.signInFailed'));
    }
  }

  @override
  Widget build(BuildContext context) {
    final localization = context.watch<FarmerLocalizationController>();
    final loading = context.watch<FarmerAppController>().otpLoading;
    final screenHeight = MediaQuery.of(context).size.height;

    return Scaffold(
      backgroundColor: AgroColors.primary,
      body: SafeArea(
        child: SingleChildScrollView(
          child: ConstrainedBox(
            constraints: BoxConstraints(minHeight: screenHeight - MediaQuery.of(context).padding.top),
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(28, 64, 28, 48),
                  child: Column(
                    children: [
                      const UlimiLogo(size: 72, onDark: true),
                      const SizedBox(height: 24),
                      Text(
                        localization.t('login.appName'),
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 30,
                          fontWeight: FontWeight.w800,
                          color: Colors.white,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        _buyerLogin ? 'Buyer & trader sign in' : localization.t(_driverLogin ? 'login.driverPortalName' : 'login.portalName'),
                        textAlign: TextAlign.center,
                        style: const TextStyle(fontSize: 16, color: Colors.white70),
                      ),
                    ],
                  ),
                ),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.fromLTRB(28, 32, 28, 28),
                  decoration: const BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.vertical(top: Radius.circular(42)),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        _otpSent
                            ? localization.t('login.enterVerificationCode')
                            : localization.t('login.welcomeBack'),
                        style: const TextStyle(
                          fontSize: 26,
                          fontWeight: FontWeight.w800,
                          color: Color(0xFF1E3557),
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        _otpSent
                            ? localization.t(_driverLogin ? 'login.codeSentDriver' : 'login.codeSentPhone')
                            : localization.t(_driverLogin ? 'login.useDriverPassword' : 'login.usePhonePassword'),
                        style: const TextStyle(fontSize: 15, color: Color(0xFF6E83A1)),
                      ),
                      const SizedBox(height: 28),

                      if (!_otpSent) ...[
                        SizedBox(
                          width: double.infinity,
                          child: SegmentedButton<String>(
                            segments: [
                              ButtonSegment(value: 'farmer', label: Text(localization.t('login.farmer'))),
                              const ButtonSegment(value: 'buyer', label: Text('Buyer')),
                              ButtonSegment(value: 'driver', label: Text(localization.t('login.driver'))),
                            ],
                            selected: {_portal},
                            showSelectedIcon: false,
                            onSelectionChanged: (selection) => setState(() {
                              _portal = selection.first;
                              _identifierCtrl.clear();
                              _error = null;
                            }),
                          ),
                        ),
                        const SizedBox(height: 24),
                        Text(
                          localization.t(_driverLogin ? 'login.driverIdentifier' : 'login.phoneNumber'),
                          style: const TextStyle(fontSize: 15, color: Color(0xFF5F7BA0)),
                        ),
                        const SizedBox(height: 12),
                        TextField(
                          controller: _identifierCtrl,
                          keyboardType: _driverLogin ? TextInputType.emailAddress : TextInputType.phone,
                          autocorrect: false,
                          onChanged: (_) { if (_error != null) setState(() => _error = null); },
                          decoration: _inputDeco(
                            hint: localization.t(_driverLogin ? 'login.enterDriverIdentifier' : 'login.enterPhoneNumber'),
                            prefix: const Padding(
                              padding: EdgeInsets.symmetric(horizontal: 14),
                              child: Icon(Icons.person_outline_rounded, color: AgroColors.primary),
                            ),
                          ),
                        ),
                        const SizedBox(height: 20),
                        Text(
                          localization.t('login.password'),
                          style: const TextStyle(fontSize: 15, color: Color(0xFF5F7BA0)),
                        ),
                        const SizedBox(height: 12),
                        TextField(
                          controller: _passwordCtrl,
                          obscureText: _obscurePassword,
                          autocorrect: false,
                          decoration: _inputDeco(
                            hint: 'Enter your password',
                            prefix: const Padding(
                              padding: EdgeInsets.symmetric(horizontal: 14),
                              child: Icon(Icons.lock_outline_rounded, color: AgroColors.primary),
                            ),
                            suffix: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                if (_biometricAvailable)
                                  IconButton(
                                    onPressed: _loginWithBiometric,
                                    tooltip: 'Sign in with $_biometricType',
                                    icon: Icon(_biometricIcon, color: AgroColors.primary),
                                  ),
                                Semantics(
                                  label: _obscurePassword ? 'Show password' : 'Hide password',
                                  button: true,
                                  child: IconButton(
                                    onPressed: () => setState(() => _obscurePassword = !_obscurePassword),
                                    tooltip: _obscurePassword ? 'Show password' : 'Hide password',
                                    icon: Icon(
                                      _obscurePassword ? Icons.visibility_off_outlined : Icons.visibility_outlined,
                                      color: const Color(0xFF7D8EA8),
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(height: 8),
                        Align(
                          alignment: Alignment.centerRight,
                          child: TextButton(
                            onPressed: () {
                              Navigator.of(context).push(
                                MaterialPageRoute(
                                  builder: (_) =>
                                      const ForgotPasswordScreen(),
                                ),
                              );
                            },
                            style: TextButton.styleFrom(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 8, vertical: 4),
                              minimumSize: Size.zero,
                              tapTargetSize:
                                  MaterialTapTargetSize.shrinkWrap,
                            ),
                            child: const Text(
                              'Forgot Password?',
                              style: TextStyle(
                                color: AgroColors.primary,
                                fontWeight: FontWeight.w600,
                                fontSize: 13,
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(height: 16),
                      ] else ...[
                        GestureDetector(
                          onTap: _otpFocusNode.requestFocus,
                          child: Semantics(
                            label: 'OTP entry. Tap to enter the 6-digit verification code.',
                            child: Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: List.generate(6, (index) {
                                final value = index < _otpCtrl.text.length ? _otpCtrl.text[index] : '•';
                                final active = index < _otpCtrl.text.length;
                                return _OtpDigitBox(value: value, active: active, index: index);
                              }),
                            ),
                          ),
                        ),
                        // Keep keyboard focus while only the six boxes paint digits.
                        Offstage(
                          child: TextField(
                            controller: _otpCtrl,
                            focusNode: _otpFocusNode,
                            keyboardType: TextInputType.number,
                            inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                            maxLength: 6,
                            showCursor: false,
                            decoration: const InputDecoration(
                              counterText: '',
                              border: InputBorder.none,
                              enabledBorder: InputBorder.none,
                              focusedBorder: InputBorder.none,
                              contentPadding: EdgeInsets.zero,
                              isCollapsed: true,
                            ),
                            onChanged: (_) => setState(() => _error = null),
                          ),
                        ),
                        const SizedBox(height: 14),
                        if (kDebugMode)
                          const Text(
                            'Development mode: any 6-digit OTP will work.',
                            style: TextStyle(fontSize: 13, color: Color(0xFF6E83A1)),
                          ),
                        const SizedBox(height: 18),
                      ],

                      if (_error != null) ...[
                        Semantics(
                          liveRegion: true,
                          label: 'Error: $_error',
                          child: Container(
                            width: double.infinity,
                            padding: const EdgeInsets.all(12),
                            decoration: BoxDecoration(
                              color: AgroColors.error.withOpacity(0.08),
                              borderRadius: BorderRadius.circular(14),
                              border: Border.all(color: AgroColors.error.withOpacity(0.18)),
                            ),
                            child: Text(
                              _error!,
                              style: const TextStyle(fontSize: 13, color: AgroColors.error),
                            ),
                          ),
                        ),
                        const SizedBox(height: 18),
                      ],

                      SizedBox(
                        width: double.infinity,
                        height: 56,
                        child: FilledButton(
                          onPressed: loading ? null : (_otpSent ? _verifyOtp : _requestOtp),
                          style: FilledButton.styleFrom(
                            backgroundColor: AgroColors.primary,
                            disabledBackgroundColor: const Color(0xFFA9C8B1),
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(18),
                            ),
                          ),
                          child: loading
                              ? const SizedBox(
                                  width: 22,
                                  height: 22,
                                  child: CircularProgressIndicator(
                                      color: Colors.white, strokeWidth: 2.5,),)
                              : Text(
                                  _otpSent ? 'Verify Code' : 'Send OTP',
                                  style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800),),
                        ),
                      ),

                      if (_otpSent) ...[
                        const SizedBox(height: 22),
                        Center(
                          child: TextButton.icon(
                            onPressed: () => setState(() {
                              _otpSent = false;
                              _otpCtrl.clear();
                              _error = null;
                            }),
                            icon: const Icon(Icons.arrow_back_rounded),
                            label: Text(localization.t('login.changeIdentifier')),
                          ),
                        ),
                      ],

                      if (!_otpSent && _biometricAvailable) ...[
                        const SizedBox(height: 20),
                        const Row(
                          children: [
                            Expanded(child: Divider()),
                            Padding(
                              padding: EdgeInsets.symmetric(horizontal: 16),
                              child: Text(
                                'OR',
                                style: TextStyle(
                                  fontSize: 13,
                                  color: Color(0xFF6E83A1),
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                            Expanded(child: Divider()),
                          ],
                        ),
                        const SizedBox(height: 20),
                        SizedBox(
                          width: double.infinity,
                          height: 56,
                          child: OutlinedButton.icon(
                            onPressed: _loginWithBiometric,
                            icon: Icon(_biometricIcon, size: 24),
                            label: Text('Sign in with $_biometricType'),
                            style: OutlinedButton.styleFrom(
                              foregroundColor: AgroColors.primary,
                              side: const BorderSide(color: AgroColors.primary, width: 2),
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(18),
                              ),
                              textStyle: const TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                        ),
                      ],

                      const SizedBox(height: 28),
                      
                      if (!_otpSent && !_driverLogin)
                        Wrap(
                          alignment: WrapAlignment.center,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            const Text(
                              "Don't have an account?",
                              style: TextStyle(color: Color(0xFF6E83A1)),
                            ),
                            TextButton(
                              onPressed: () async {
                                if (_buyerLogin) {
                                  final saved = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => const MarketForm(Task.signup)));
                                  if (saved == true && context.mounted) {
                                    ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Account created. Sign in with your phone number.')));
                                  }
                                  return;
                                }
                                final apiClient = context.read<FarmerAppController>().api;
                                Navigator.of(context).push(
                                  MaterialPageRoute(
                                    builder: (_) => ChangeNotifierProvider(
                                      create: (_) => RegistrationNotifier(apiClient),
                                      child: const RegistrationWrapperScreen(),
                                    ),
                                  ),
                                );
                              },
                              style: TextButton.styleFrom(
                                padding: const EdgeInsets.symmetric(horizontal: 12),
                                minimumSize: Size.zero,
                                tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                              ),
                              child: const Text('Sign up', style: TextStyle(color: AgroColors.primary, fontWeight: FontWeight.w700, fontSize: 15)),
                            ),
                          ],
                        ),

                      if (_otpSent) ...[
                        const SizedBox(height: 10),
                        Center(
                          child: _resendCountdown > 0
                              ? Text(
                                  'Resend code in ${_resendCountdown}s',
                                  style: const TextStyle(fontSize: 13, color: Color(0xFF6E83A1)),
                                )
                              : TextButton(
                                  onPressed: _requestOtp,
                                  child: const Text('Resend Code'),
                                ),
                        ),
                      ],
                      if (!_otpSent)
                        Padding(
                          padding: const EdgeInsets.only(top: 20),
                          child: Center(
                            child: TextButton.icon(
                              onPressed: () => _showServerSwitchDialog(context),
                              icon: const Icon(
                                Icons.cloud_outlined,
                                size: 16,
                                color: Color(0xFF6E83A1),
                              ),
                              label: Text(
                                'Server: ${_displayHost(context.watch<FarmerAppController>().currentApiBaseUrl)}',
                                style: const TextStyle(
                                  fontSize: 12,
                                  color: Color(0xFF6E83A1),
                                ),
                              ),
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  String _displayHost(String rawUrl) {
    final uri = Uri.tryParse(rawUrl);
    if (uri == null || uri.host.isEmpty) return rawUrl;
    return uri.hasPort ? '${uri.host}:${uri.port}' : uri.host;
  }

  void _showServerSwitchDialog(BuildContext context) {
    final appCtrl = context.read<FarmerAppController>();
    final urlCtrl = TextEditingController(text: appCtrl.currentApiBaseUrl);

    unawaited(
      showDialog<void>(
        context: context,
        builder: (dialogCtx) => AlertDialog(
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          title: const Text('Backend Server (NeonDB)'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                'Choose or enter the Ulimi Connect API URL:',
                style: TextStyle(fontSize: 13, color: Color(0xFF6E83A1)),
              ),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  ActionChip(
                    label: const Text('Render Cloud'),
                    onPressed: () => urlCtrl.text = AppConfig.productionApiBase,
                  ),
                  ActionChip(
                    label: const Text('Local USB (127.0.0.1)'),
                    onPressed: () => urlCtrl.text = AppConfig.localApiBase,
                  ),
                ],
              ),
              const SizedBox(height: 12),
              TextField(
                controller: urlCtrl,
                keyboardType: TextInputType.url,
                decoration: InputDecoration(
                  hintText: AppConfig.productionApiBase,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(12),
                  ),
                  contentPadding: const EdgeInsets.symmetric(
                    horizontal: 14,
                    vertical: 12,
                  ),
                ),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(dialogCtx).pop(),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () async {
                final candidate = urlCtrl.text.trim();
                final messenger = ScaffoldMessenger.of(context);
                final dialogNav = Navigator.of(dialogCtx);
                if (!ApiUrlService.isValidUrl(candidate)) {
                  messenger.showSnackBar(
                    const SnackBar(
                      content: Text('Enter a valid http:// or https:// URL'),
                      backgroundColor: AgroColors.error,
                    ),
                  );
                  return;
                }
                final saved = await appCtrl.updateApiBaseUrl(candidate);
                dialogNav.pop();
                if (mounted) {
                  messenger.showSnackBar(
                    SnackBar(content: Text('Server set to $saved')),
                  );
                }
              },
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );
  }

  InputDecoration _inputDeco({
    required String hint,
    Widget? prefix,
    Widget? suffix,
  }) => InputDecoration(
      hintText: hint,
      prefixIcon: prefix,
      suffixIcon: suffix,
      filled: true,
      fillColor: Colors.white,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(18),
        borderSide: const BorderSide(color: Color(0xFFD8E1ED)),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(18),
        borderSide: const BorderSide(color: Color(0xFFD8E1ED)),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(18),
        borderSide: const BorderSide(color: AgroColors.primary, width: 2),
      ),
    );
}

class _OtpDigitBox extends StatelessWidget {
  const _OtpDigitBox({required this.value, required this.active, required this.index});

  final String value;
  final bool active;
  final int index;

  @override
  Widget build(BuildContext context) => Semantics(
      label: active
          ? 'OTP digit ${index + 1}: $value'
          : 'OTP digit ${index + 1}: empty',
      textField: true,
      child: Container(
        width: 44,
        height: 72,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(
            color: active ? AgroColors.primary : const Color(0xFFD8E1ED),
            width: active ? 2 : 1.5,
          ),
        ),
        child: Text(
          value,
          style: TextStyle(
            fontSize: 24,
            fontWeight: FontWeight.w800,
            color: active ? const Color(0xFF1E3557) : const Color(0xFF6E83A1),
          ),
        ),
      ),
    );
}
