import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_url_service.dart';
import '../../core/biometric_service.dart';
import '../../core/farmer_app_controller.dart';
import '../../core/l10n/farmer_localization.dart';
import '../../core/theme.dart';

/// Settings & Account screen for the farmer app.
///
/// Provides language toggle, profile summary, help, about, sign-out.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  bool _notificationsOn = true;
  bool _biometricOn = false;
  bool _hearThisAutoPlay = false;
  bool _biometricAvailable = false;
  String _biometricType = 'Biometric';
  String _currentApiUrl = '';

  @override
  void initState() {
    super.initState();
    _checkBiometric();
    _loadApiUrl();
  }

  Future<void> _loadApiUrl() async {
    final url = await ApiUrlService.getApiUrl();
    if (mounted) {
      setState(() => _currentApiUrl = url);
    }
  }

  Future<void> _checkBiometric() async {
    final biometric = BiometricService();
    final available = await biometric.canAuthenticate();
    final enabled = await biometric.isBiometricEnabled();
    
    if (available) {
      final types = await biometric.getAvailableBiometrics();
      final typeName = biometric.getBiometricTypeName(types);
      
      if (mounted) {
        setState(() {
          _biometricAvailable = true;
          _biometricOn = enabled;
          _biometricType = typeName;
        });
      }
    }
  }

  Future<void> _toggleBiometric(bool value) async {
    if (!_biometricAvailable) {
      _showBiometricNotAvailable();
      return;
    }

    if (value) {
      // Enable biometric
      final biometric = BiometricService();
      final authenticated = await biometric.authenticate(
        reason: 'Authenticate to enable $_biometricType login',
      );

      if (authenticated) {
        if (!mounted) return;
        final ctrl = context.read<FarmerAppController>();
        final userId = ctrl.user?['id']?.toString() ?? 
                       ctrl.farmerId ?? 
                       'unknown';
        
        await biometric.enableBiometric(userId);
        
        if (mounted) {
          setState(() => _biometricOn = true);
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text('$_biometricType login enabled'),
              backgroundColor: AgroColors.success,
            ),
          );
        }
      }
    } else {
      // Disable biometric
      final confirmed = await _confirmDisableBiometric();
      if (confirmed) {
        await BiometricService().disableBiometric();
        if (mounted) {
          setState(() => _biometricOn = false);
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text('Biometric login disabled'),
            ),
          );
        }
      }
    }
  }

  Future<bool> _confirmDisableBiometric() async {
    final result = await showDialog<bool>(
      context: context,
      builder: (_) => AlertDialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Text('Disable Biometric Login'),
        content: Text('Are you sure you want to disable $_biometricType login?'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Disable'),
          ),
        ],
      ),
    );
    return result ?? false;
  }

  void _showBiometricNotAvailable() {
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: const Text('Biometric Not Available'),
        content: const Text(
          'Biometric authentication is not available on this device. '
          'Please ensure you have enrolled fingerprint or face recognition in your device settings.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('OK'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: agroAppBar(context, context.watch<FarmerLocalizationController>().t('settings.title')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 40),
        children: [
          // ── Account summary ──────────────────────────────
          _ProfileCard(),
          const SizedBox(height: 20),

          // ── Preferences ──────────────────────────────────
          _SectionHeader(title: context.watch<FarmerLocalizationController>().t('settings.preferences')),
          _TileSwitch(
            icon: Icons.notifications_active_rounded,
            title: context.watch<FarmerLocalizationController>().t('settings.pushNotifications'),
            subtitle: context.watch<FarmerLocalizationController>().t('settings.pushNotificationsSubtitle'),
            value: _notificationsOn,
            onChanged: (v) => setState(() => _notificationsOn = v),
          ),
          _TileSwitch(
            icon: Icons.fingerprint_rounded,
            title: context.watch<FarmerLocalizationController>().t('settings.biometricLogin', args: {'value': _biometricType}),
            subtitle: _biometricAvailable 
                ? context.watch<FarmerLocalizationController>().t('settings.biometricLoginSubtitleEnabled', args: {'value': _biometricType})
                : context.watch<FarmerLocalizationController>().t('settings.biometricLoginSubtitleDisabled'),
            value: _biometricOn,
            onChanged: _toggleBiometric,
          ),
          _TileSwitch(
            icon: Icons.record_voice_over_rounded,
            title: context.watch<FarmerLocalizationController>().t('settings.hearThis'),
            subtitle: context.watch<FarmerLocalizationController>().t('settings.hearThisSubtitle'),
            value: _hearThisAutoPlay,
            onChanged: (v) => setState(() => _hearThisAutoPlay = v),
          ),
          _TileDropdown(
            icon: Icons.translate_rounded,
            title: context.watch<FarmerLocalizationController>().t('settings.language'),
            value: context.watch<FarmerLocalizationController>().currentLanguageOption.name,
            items: context
                .watch<FarmerLocalizationController>()
                .languageOptions
                .map((option) => option.name)
                .toList(growable: false),
            onChanged: (value) {
              if (value == null) {
                return;
              }
              final localization = context.read<FarmerLocalizationController>();
              final option = localization.languageOptions.firstWhere(
                (entry) => entry.name == value,
                orElse: () => localization.currentLanguageOption,
              );
              unawaited(localization.setLanguage(option.code));
            },
          ),
          const SizedBox(height: 20),

          // ── Support ──────────────────────────────────────
          _SectionHeader(title: context.watch<FarmerLocalizationController>().t('settings.helpSupport')),
          _TileNav(
            icon: Icons.dns_rounded,
            title: context.watch<FarmerLocalizationController>().t('settings.serverConfiguration'),
            subtitle: _currentApiUrl.isNotEmpty 
                ? _currentApiUrl 
                : context.watch<FarmerLocalizationController>().t('settings.serverLoading'),
            onTap: () => _showApiUrlDialog(context),
          ),
          _TileNav(
            icon: Icons.headset_mic_rounded,
            title: context.watch<FarmerLocalizationController>().t('settings.helpSupport'),
            subtitle: context.watch<FarmerLocalizationController>().t('settings.helpSubtitle'),
            onTap: () => _showHelp(context),
          ),
          _TileNav(
            icon: Icons.privacy_tip_rounded,
            title: context.watch<FarmerLocalizationController>().t('settings.dataPrivacy'),
            subtitle: context.watch<FarmerLocalizationController>().t('settings.dataPrivacySubtitle'),
            onTap: () {},
          ),
          _TileNav(
            icon: Icons.info_outline_rounded,
            title: context.watch<FarmerLocalizationController>().t('settings.about'),
            subtitle: context.watch<FarmerLocalizationController>().t('settings.aboutSubtitle'),
            onTap: () {},
          ),
          const SizedBox(height: 28),

          // ── Sign out ─────────────────────────────────────
          SizedBox(
            width: double.infinity,
            height: 52,
            child: Semantics(
              button: true,
              label: context.watch<FarmerLocalizationController>().t('settings.signOutLabel'),
              child: OutlinedButton.icon(
                onPressed: () => _confirmSignOut(context),
                icon: const Icon(Icons.logout_rounded, size: 20),
                label: Text(context.watch<FarmerLocalizationController>().t('common.signOut')),
                style: OutlinedButton.styleFrom(
                  foregroundColor: AgroColors.error,
                  side: const BorderSide(color: AgroColors.error),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                  ),
                  textStyle: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 15,
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );

  // ── Dialogs ──────────────────────────────────────────────

  void _showApiUrlDialog(BuildContext context) {
    final controller = TextEditingController(text: _currentApiUrl);
    final localization = context.read<FarmerLocalizationController>();
    
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: Text(localization.t('settings.serverConfiguration')),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              localization.t('settings.serverEnterUrl'),
              style: const TextStyle(fontSize: 14, color: AgroColors.textSecondary),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: controller,
              decoration: InputDecoration(
                hintText: 'http://192.168.1.10:8000',
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                ),
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 12,
                ),
              ),
              keyboardType: TextInputType.url,
            ),
            const SizedBox(height: 12),
            Text(
              localization.t('settings.serverRestartNote'),
              style: const TextStyle(
                fontSize: 12,
                color: AgroColors.warning,
                fontStyle: FontStyle.italic,
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: Text(localization.t('common.cancel')),
          ),
          TextButton(
            onPressed: () async {
              await ApiUrlService.resetToDefault();
              controller.text = ApiUrlService.getDefaultUrl();
              if (context.mounted) {
                ScaffoldMessenger.of(context).showSnackBar(
                  SnackBar(content: Text(localization.t('settings.serverResetSuccess'))),
                );
              }
            },
            child: Text(localization.t('common.reset')),
          ),
          TextButton(
            onPressed: () async {
              final newUrl = controller.text.trim();
              
              if (!ApiUrlService.isValidUrl(newUrl)) {
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(
                    SnackBar(
                      content: Text(localization.t('settings.invalidUrl')),
                      backgroundColor: AgroColors.error,
                    ),
                  );
                }
                return;
              }
              
              await ApiUrlService.setApiUrl(newUrl);
              
              if (context.mounted) {
                Navigator.pop(context);
                setState(() => _currentApiUrl = newUrl);
                
                unawaited(showDialog(
                  context: context,
                  builder: (_) => AlertDialog(
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(16),
                    ),
                    title: Text(localization.t('settings.restartRequiredTitle')),
                    content: Text(localization.t('settings.restartRequiredMessage')),
                    actions: [
                      TextButton(
                        onPressed: () => Navigator.pop(context),
                        child: Text(localization.t('common.ok')),
                      ),
                    ],
                  ),
                ),);
              }
            },
            child: Text(localization.t('common.save')),
          ),
        ],
      ),
    );
  }

  void _confirmSignOut(BuildContext context) {
    final localization = context.read<FarmerLocalizationController>();
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: Text(localization.t('settings.signOutTitle')),
        content: Text(localization.t('settings.signOutMessage')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: Text(localization.t('common.cancel')),
          ),
          TextButton(
            onPressed: () async {
              Navigator.pop(context); // close dialog
              await context.read<FarmerAppController>().signOut();
              
              // Pop all routes to go back to root
              if (context.mounted) {
                Navigator.of(context).popUntil((route) => route.isFirst);
              }
            },
            child: Text(localization.t('common.signOut'),
                style: const TextStyle(color: AgroColors.error),),
          ),
        ],
      ),
    );
  }

  void _showHelp(BuildContext context) {
    final localization = context.read<FarmerLocalizationController>();
    showModalBottomSheet(
      context: context,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (_) => Padding(
        padding: const EdgeInsets.fromLTRB(24, 24, 24, 40),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 40,
              height: 4,
              decoration: BoxDecoration(
                color: AgroColors.cardBorder,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
            const SizedBox(height: 20),
            const Icon(Icons.headset_mic_rounded,
                size: 48, color: AgroColors.primary,),
            const SizedBox(height: 12),
            Text(localization.t('settings.helpTitle'),
                style: const TextStyle(
                    fontSize: 20,
                    fontWeight: FontWeight.w800,
                    color: AgroColors.textPrimary,),),
            const SizedBox(height: 8),
            Text(
              localization.t('settings.helpMessage'),
              textAlign: TextAlign.center,
              style: const TextStyle(
                  fontSize: 14, color: AgroColors.textSecondary, height: 1.5,),
            ),
            const SizedBox(height: 20),
            SizedBox(
              width: double.infinity,
              height: 52,
              child: ElevatedButton.icon(
                onPressed: () {},
                icon: const Icon(Icons.phone_rounded, size: 20),
                label: Text(localization.t('settings.callHelpline')),
                style: ElevatedButton.styleFrom(
                  backgroundColor: AgroColors.primary,
                  foregroundColor: Colors.white,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                  ),
                  textStyle: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 15,
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ─── Private widgets ────────────────────────────────────────────────

class _SectionHeader extends StatelessWidget {
  const _SectionHeader({required this.title});
  final String title;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.only(left: 4, bottom: 8),
      child: Text(
        title,
        style: const TextStyle(
          fontSize: 13,
          fontWeight: FontWeight.w800,
          color: AgroColors.textSecondary,
          letterSpacing: 0.5,
        ),
      ),
    );
}

class _ProfileCard extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<FarmerAppController>();
    final p = ctrl.profile ?? <String, dynamic>{};
    final first = p['first_name']?.toString() ?? '';
    final last = p['last_name']?.toString() ?? '';
    final name = '$first $last'.trim();
    final initials =
        '${first.isNotEmpty ? first[0] : ''}${last.isNotEmpty ? last[0] : ''}'
            .toUpperCase();
    final nrc = p['nrc_number']?.toString() ?? '';
    final camp = p['camp_extension']?.toString() ?? '';
    final verified = p['verification_status']?.toString().toUpperCase() == 'VERIFIED';

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: AgroColors.cardBorder),
      ),
      child: Row(
        children: [
          CircleAvatar(
            radius: 28,
            backgroundColor: AgroColors.primary.withAlpha(25),
            child: Text(initials,
                style: const TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.w800,
                    color: AgroColors.primary,),),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(name.isNotEmpty ? name : 'Farmer',
                    style: const TextStyle(
                        fontSize: 17,
                        fontWeight: FontWeight.w800,
                        color: AgroColors.textPrimary,),),
                const SizedBox(height: 2),
                Text(
                    '${nrc.isNotEmpty ? 'NRC: $nrc' : ''}${camp.isNotEmpty ? '  ·  $camp Camp' : ''}',
                    style: const TextStyle(
                        fontSize: 13, color: AgroColors.textSecondary,),),
              ],
            ),
          ),
          if (verified)
            Semantics(
              label: 'Account verified',
              child: Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                decoration: BoxDecoration(
                  color: AgroColors.success.withAlpha(25),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: const Text('Verified',
                    style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: AgroColors.success,),),
              ),
            ),
        ],
      ),
    );
  }
}

class _TileSwitch extends StatelessWidget {
  const _TileSwitch({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.value,
    required this.onChanged,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.only(bottom: 2),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 4),
        leading: _IconCircle(icon: icon),
        title: Text(title,
            style: const TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: AgroColors.textPrimary,),),
        subtitle: Text(subtitle,
            style: const TextStyle(
                fontSize: 12, color: AgroColors.textSecondary,),),
        trailing: Switch.adaptive(
          value: value,
          onChanged: onChanged,
          activeTrackColor: AgroColors.primary,
        ),
      ),
    );
}

class _TileDropdown extends StatelessWidget {
  const _TileDropdown({
    required this.icon,
    required this.title,
    required this.value,
    required this.items,
    required this.onChanged,
  });

  final IconData icon;
  final String title;
  final String value;
  final List<String> items;
  final ValueChanged<String?> onChanged;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.only(bottom: 2),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 4),
        leading: _IconCircle(icon: icon),
        title: Text(title,
            style: const TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: AgroColors.textPrimary,),),
        trailing: Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          decoration: BoxDecoration(
            color: AgroColors.primary.withAlpha(15),
            borderRadius: BorderRadius.circular(10),
          ),
          child: DropdownButton<String>(
            value: value,
            underline: const SizedBox.shrink(),
            isDense: true,
            style: const TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.w700,
              color: AgroColors.primary,
            ),
            items: items
                .map((e) => DropdownMenuItem(value: e, child: Text(e)))
                .toList(),
            onChanged: onChanged,
          ),
        ),
      ),
    );
}

class _TileNav extends StatelessWidget {
  const _TileNav({
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.only(bottom: 2),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 4),
        leading: _IconCircle(icon: icon),
        title: Text(title,
            style: const TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: AgroColors.textPrimary,),),
        subtitle: Text(subtitle,
            style: const TextStyle(
                fontSize: 12, color: AgroColors.textSecondary,),),
        trailing: const Icon(Icons.chevron_right_rounded,
            color: AgroColors.textSecondary,),
        onTap: onTap,
      ),
    );
}

class _IconCircle extends StatelessWidget {
  const _IconCircle({required this.icon});
  final IconData icon;

  @override
  Widget build(BuildContext context) => Container(
      width: 40,
      height: 40,
      decoration: BoxDecoration(
        color: AgroColors.primary.withAlpha(20),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Icon(icon, color: AgroColors.primary, size: 20,), // Individual labels set at ListTile level
    );
}
