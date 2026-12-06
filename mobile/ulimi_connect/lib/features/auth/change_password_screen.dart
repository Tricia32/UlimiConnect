import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/farmer_app_controller.dart';
import '../../core/theme.dart';

/// Screen shown when a farmer must change their temporary password
/// before they can use the app (must_change_password flag is set).
class ChangePasswordScreen extends StatefulWidget {
  const ChangePasswordScreen({
    super.key,
    required this.onPasswordChanged,
  });

  /// Called after the password has been successfully changed and
  /// fresh tokens have been stored.
  final VoidCallback onPasswordChanged;

  @override
  State<ChangePasswordScreen> createState() => _ChangePasswordScreenState();
}

class _ChangePasswordScreenState extends State<ChangePasswordScreen> {
  final _currentPasswordCtrl = TextEditingController();
  final _newPasswordCtrl = TextEditingController();
  final _confirmPasswordCtrl = TextEditingController();

  bool _obscureCurrent = true;
  bool _obscureNew = true;
  bool _obscureConfirm = true;
  bool _loading = false;
  String? _error;
  String? _success;

  @override
  void dispose() {
    _currentPasswordCtrl.dispose();
    _newPasswordCtrl.dispose();
    _confirmPasswordCtrl.dispose();
    super.dispose();
  }

  /// Client-side validation before calling the API.
  String? _validate() {
    final current = _currentPasswordCtrl.text;
    final newPw = _newPasswordCtrl.text;
    final confirm = _confirmPasswordCtrl.text;

    if (current.isEmpty) return 'Enter your current (temporary) password.';
    if (newPw.isEmpty) return 'Enter a new password.';
    if (newPw.length < 8) return 'New password must be at least 8 characters.';
    if (!RegExp('[A-Za-z]').hasMatch(newPw)) {
      return 'New password must contain at least one letter.';
    }
    if (!RegExp(r'\d').hasMatch(newPw)) {
      return 'New password must contain at least one number.';
    }
    if (newPw == current) {
      return 'New password must be different from the current password.';
    }
    if (confirm.isEmpty) return 'Confirm your new password.';
    if (newPw != confirm) return 'Passwords do not match.';
    return null;
  }

  Future<void> _submit() async {
    final validationError = _validate();
    if (validationError != null) {
      setState(() {
        _error = validationError;
        _success = null;
      });
      return;
    }

    setState(() {
      _loading = true;
      _error = null;
      _success = null;
    });

    final ctrl = context.read<FarmerAppController>();
    final result = await ctrl.changePassword(
      oldPassword: _currentPasswordCtrl.text,
      newPassword: _newPasswordCtrl.text,
      confirmPassword: _confirmPasswordCtrl.text,
    );

    if (!mounted) return;

    if (result == null) {
      // Success — controller has already updated tokens.
      setState(() {
        _loading = false;
        _success = 'Password changed successfully! Signing you in…';
      });
      await Future.delayed(const Duration(milliseconds: 800));
      if (mounted) widget.onPasswordChanged();
    } else {
      setState(() {
        _loading = false;
        _error = result;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final screenHeight = MediaQuery.of(context).size.height;

    return Scaffold(
      backgroundColor: AgroColors.primary,
      body: SafeArea(
        child: SingleChildScrollView(
          child: ConstrainedBox(
            constraints: BoxConstraints(
              minHeight:
                  screenHeight - MediaQuery.of(context).padding.top,
            ),
            child: Column(
              children: [
                // ── Header ──────────────────────────────────────
                Padding(
                  padding: const EdgeInsets.fromLTRB(28, 48, 28, 36),
                  child: Column(
                  children: [
                    const UlimiLogo(size: 60, onDark: true),
                    const SizedBox(height: 16),
                    Container(
                      width: 72,
                      height: 72,
                      decoration: BoxDecoration(
                        color: Colors.white.withValues(alpha: 0.15),
                        shape: BoxShape.circle,
                      ),
                      child: const Icon(
                        Icons.lock_reset_rounded,
                        color: Colors.white,
                        size: 38,
                      ),
                    ),
                    const SizedBox(height: 20),
                      const Text(
                        'Change Your Password',
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          fontSize: 26,
                          fontWeight: FontWeight.w800,
                          color: Colors.white,
                        ),
                      ),
                      const SizedBox(height: 8),
                      const Text(
                        'Your account uses a temporary password.\n'
                        'Please set a new password to continue.',
                        textAlign: TextAlign.center,
                        style:
                            TextStyle(fontSize: 15, color: Colors.white70),
                      ),
                    ],
                  ),
                ),

                // ── Form card ───────────────────────────────────
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.fromLTRB(28, 32, 28, 28),
                  decoration: const BoxDecoration(
                    color: Colors.white,
                    borderRadius:
                        BorderRadius.vertical(top: Radius.circular(42)),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Set a new password',
                        style: TextStyle(
                          fontSize: 22,
                          fontWeight: FontWeight.w800,
                          color: Color(0xFF1E3557),
                        ),
                      ),
                      const SizedBox(height: 6),
                      const Text(
                        'Must be at least 8 characters with a letter and a number.',
                        style: TextStyle(
                            fontSize: 14, color: Color(0xFF6E83A1),),
                      ),
                      const SizedBox(height: 24),

                      // Current password
                      const Text(
                        'Current password',
                        style: TextStyle(
                            fontSize: 15, color: Color(0xFF5F7BA0),),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: _currentPasswordCtrl,
                        obscureText: _obscureCurrent,
                        autocorrect: false,
                        textInputAction: TextInputAction.next,
                        decoration: _inputDeco(
                          hint: 'Temporary password you received',
                          prefix: const Padding(
                            padding:
                                EdgeInsets.symmetric(horizontal: 14),
                            child: Icon(Icons.lock_outline_rounded,
                                color: AgroColors.primary,),
                          ),
                          suffix: _visibilityToggle(
                            obscure: _obscureCurrent,
                            onTap: () => setState(
                                () => _obscureCurrent = !_obscureCurrent,),
                          ),
                        ),
                      ),
                      const SizedBox(height: 20),

                      // New password
                      const Text(
                        'New password',
                        style: TextStyle(
                            fontSize: 15, color: Color(0xFF5F7BA0),),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: _newPasswordCtrl,
                        obscureText: _obscureNew,
                        autocorrect: false,
                        textInputAction: TextInputAction.next,
                        decoration: _inputDeco(
                          hint: 'At least 8 characters',
                          prefix: const Padding(
                            padding:
                                EdgeInsets.symmetric(horizontal: 14),
                            child: Icon(Icons.lock_rounded,
                                color: AgroColors.primary,),
                          ),
                          suffix: _visibilityToggle(
                            obscure: _obscureNew,
                            onTap: () => setState(
                                () => _obscureNew = !_obscureNew,),
                          ),
                        ),
                        onChanged: (_) => setState(() {}),
                      ),
                      const SizedBox(height: 8),
                      _PasswordStrengthIndicator(
                        password: _newPasswordCtrl.text,
                      ),
                      const SizedBox(height: 20),

                      // Confirm password
                      const Text(
                        'Confirm new password',
                        style: TextStyle(
                            fontSize: 15, color: Color(0xFF5F7BA0),),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: _confirmPasswordCtrl,
                        obscureText: _obscureConfirm,
                        autocorrect: false,
                        textInputAction: TextInputAction.done,
                        onSubmitted: (_) => _submit(),
                        decoration: _inputDeco(
                          hint: 'Re-enter new password',
                          prefix: const Padding(
                            padding:
                                EdgeInsets.symmetric(horizontal: 14),
                            child: Icon(Icons.lock_rounded,
                                color: AgroColors.primary,),
                          ),
                          suffix: _visibilityToggle(
                            obscure: _obscureConfirm,
                            onTap: () => setState(
                                () => _obscureConfirm = !_obscureConfirm,),
                          ),
                        ),
                      ),
                      const SizedBox(height: 24),

                      // Error / success banners
                      if (_error != null) ...[
                        _Banner(
                          text: _error!,
                          color: AgroColors.error,
                          icon: Icons.error_outline_rounded,
                        ),
                        const SizedBox(height: 16),
                      ],
                      if (_success != null) ...[
                        _Banner(
                          text: _success!,
                          color: AgroColors.success,
                          icon: Icons.check_circle_outline_rounded,
                        ),
                        const SizedBox(height: 16),
                      ],

                      // Submit button
                      SizedBox(
                        width: double.infinity,
                        height: 56,
                        child: FilledButton(
                          onPressed: _loading ? null : _submit,
                          style: FilledButton.styleFrom(
                            backgroundColor: AgroColors.primary,
                            disabledBackgroundColor:
                                const Color(0xFFA9C8B1),
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(18),
                            ),
                          ),
                          child: _loading
                              ? const SizedBox(
                                  width: 22,
                                  height: 22,
                                  child: CircularProgressIndicator(
                                    color: Colors.white,
                                    strokeWidth: 2.5,
                                  ),
                                )
                              : const Text(
                                  'Change Password',
                                  style: TextStyle(
                                    fontSize: 16,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                        ),
                      ),

                      const SizedBox(height: 28),
                      const Center(
                        child: Text(
                          'You can also change your password on the web portal.',
                          textAlign: TextAlign.center,
                          style: TextStyle(
                              fontSize: 12, color: Color(0xFF6E83A1),),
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

  Widget _visibilityToggle({
    required bool obscure,
    required VoidCallback onTap,
  }) => IconButton(
      onPressed: onTap,
      icon: Icon(
        obscure
            ? Icons.visibility_off_outlined
            : Icons.visibility_outlined,
        color: const Color(0xFF7D8EA8),
      ),
    );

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
      contentPadding:
          const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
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
        borderSide:
            const BorderSide(color: AgroColors.primary, width: 2),
      ),
    );
}

// ─── Password-strength indicator ────────────────────────────────────────────

class _PasswordStrengthIndicator extends StatelessWidget {
  const _PasswordStrengthIndicator({required this.password});

  final String password;

  @override
  Widget build(BuildContext context) {
    if (password.isEmpty) return const SizedBox.shrink();

    final hasLetter = RegExp('[A-Za-z]').hasMatch(password);
    final hasDigit = RegExp(r'\d').hasMatch(password);
    final hasLength = password.length >= 8;
    final hasSpecial = RegExp('[^A-Za-z0-9]').hasMatch(password);

    var score = 0;
    if (hasLength) score++;
    if (hasLetter) score++;
    if (hasDigit) score++;
    if (hasSpecial) score++;

    final Color barColor;
    final String label;
    switch (score) {
      case 0:
      case 1:
        barColor = AgroColors.error;
        label = 'Weak';
      case 2:
        barColor = AgroColors.warning;
        label = 'Fair';
      case 3:
        barColor = AgroColors.info;
        label = 'Good';
      default:
        barColor = AgroColors.success;
        label = 'Strong';
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: List.generate(4, (i) => Expanded(
              child: Container(
                height: 4,
                margin: EdgeInsets.only(right: i < 3 ? 6 : 0),
                decoration: BoxDecoration(
                  color: i < score ? barColor : const Color(0xFFD8E1ED),
                  borderRadius: BorderRadius.circular(2),
                ),
              ),
            ),),
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            Text(
              label,
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w600,
                color: barColor,
              ),
            ),
            const Spacer(),
            _Requirement(met: hasLength, text: '8+ chars'),
            const SizedBox(width: 10),
            _Requirement(met: hasLetter, text: 'Letter'),
            const SizedBox(width: 10),
            _Requirement(met: hasDigit, text: 'Number'),
          ],
        ),
      ],
    );
  }
}

class _Requirement extends StatelessWidget {
  const _Requirement({required this.met, required this.text});

  final bool met;
  final String text;

  @override
  Widget build(BuildContext context) => Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(
          met ? Icons.check_circle_rounded : Icons.circle_outlined,
          size: 14,
          color: met ? AgroColors.success : const Color(0xFFA0AEC0),
        ),
        const SizedBox(width: 3),
        Text(
          text,
          style: TextStyle(
            fontSize: 11,
            color: met ? AgroColors.success : const Color(0xFFA0AEC0),
          ),
        ),
      ],
    );
}

// ─── Reusable banner ────────────────────────────────────────────────────────

class _Banner extends StatelessWidget {
  const _Banner({
    required this.text,
    required this.color,
    required this.icon,
  });

  final String text;
  final Color color;
  final IconData icon;

  @override
  Widget build(BuildContext context) => Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: color.withValues(alpha: 0.18)),
      ),
      child: Row(
        children: [
          Icon(icon, size: 20, color: color),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              text,
              style: TextStyle(fontSize: 13, color: color),
            ),
          ),
        ],
      ),
    );
}
