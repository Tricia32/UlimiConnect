import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'l10n/farmer_localization.dart';
import 'tts_service.dart';

/// Ulimi Connect brand logo used on auth screens.
class UlimiLogo extends StatelessWidget {
  const UlimiLogo({super.key, this.size = 80, this.onDark = false});

  final double size;
  final bool onDark;

  @override
  Widget build(BuildContext context) => Image.asset(
    onDark ? 'assets/logo_on_dark.png' : 'assets/splash_logo.png',
    width: size,
    height: size,
    fit: BoxFit.contain,
    errorBuilder: (_, __, ___) => const Icon(Icons.eco_outlined, color: Colors.white, size: 52),
  );
}

/// ─── Ulimi Connect brand palette ───────────────────────────────────────────────
class AgroColors {
  AgroColors._();

  // Primary greens
  static const Color primary = Color(0xFF1B6B2A);
  static const Color primaryDark = Color(0xFF145520);
  static const Color primaryLight = Color(0xFFEAF6E8);
  static const Color appBarGreen = Color(0xFF1B5E20);

  // Accent / golden
  static const Color golden = Color(0xFFD4A017);
  static const Color goldenLight = Color(0xFFFFF4DB);
  static const Color goldenBorder = Color(0xFFE8B930);

  // Semantic
  static const Color success = Color(0xFF2E7D32);
  static const Color warning = Color(0xFFF9A825);
  static const Color error = Color(0xFFC62828);
  static const Color info = Color(0xFF1565C0);
  static const Color pending = Color(0xFFEF6C00);
  static const Color successBright = Color(0xFF22C55E);
  static const Color amber = Color(0xFFF59E0B);

  // Surfaces
  static const Color background = Color(0xFFF5F7F2);
  static const Color surface = Colors.white;
  static const Color cardBorder = Color(0xFFD9E3D1);
  static const Color divider = Color(0xFFE0E0E0);

  // Text
  static const Color textPrimary = Color(0xFF1A1A1A);
  static const Color textSecondary = Color(0xFF617168);
  static const Color textOnPrimary = Colors.white;

  // Severity colours (CropGuard)
  static const Color severityCritical = Color(0xFFC62828);
  static const Color severityHigh = Color(0xFFEF6C00);
  static const Color severityMedium = Color(0xFFF9A825);
  static const Color severityLow = Color(0xFF2E7D32);

  // Provider brand colours
  static const Color mtnYellow = Color(0xFFFFC107);
  static const Color airtelRed = Color(0xFFE53935);
  static const Color bankBlue = Color(0xFF1565C0);
}

/// ─── App-wide theme ────────────────────────────────────────────────────────
ThemeData agroTheme() {
  final scheme = ColorScheme.fromSeed(
    seedColor: AgroColors.primary,
  );

  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: AgroColors.background,
    appBarTheme: const AppBarTheme(
      centerTitle: false,
      backgroundColor: AgroColors.appBarGreen,
      foregroundColor: AgroColors.textOnPrimary,
      elevation: 0,
      iconTheme: IconThemeData(color: AgroColors.textOnPrimary),
      titleTextStyle: TextStyle(
        color: AgroColors.textOnPrimary,
        fontSize: 18,
        fontWeight: FontWeight.w700,
      ),
    ),
    cardTheme: CardThemeData(
      color: AgroColors.surface,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: AgroColors.cardBorder),
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: AgroColors.primary,
        foregroundColor: AgroColors.textOnPrimary,
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 14),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: AgroColors.primary,
        side: const BorderSide(color: AgroColors.primary),
        padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 14),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
      ),
    ),
    bottomNavigationBarTheme: const BottomNavigationBarThemeData(
      type: BottomNavigationBarType.fixed,
      backgroundColor: AgroColors.surface,
      selectedItemColor: AgroColors.primary,
      unselectedItemColor: AgroColors.textSecondary,
      selectedLabelStyle: TextStyle(fontSize: 11, fontWeight: FontWeight.w600),
      unselectedLabelStyle: TextStyle(fontSize: 11),
    ),
    dividerTheme: const DividerThemeData(
      color: AgroColors.divider,
      thickness: 1,
    ),
  );
}

/// ─── Shared widgets ────────────────────────────────────────────────────────

/// Green-dark app bar used on detail/sub-screens.
AppBar agroAppBar(
  BuildContext context,
  String title, {
  List<Widget>? actions,
  bool showBack = true,
}) => AppBar(
    title: Text(title),
    automaticallyImplyLeading: showBack,
    actions: [
      if (actions != null) ...actions,
      const LanguageMenuButton(),
    ],
  );

class LanguageMenuButton extends StatelessWidget {
  const LanguageMenuButton({super.key});

  @override
  Widget build(BuildContext context) {
    final localization = context.watch<FarmerLocalizationController>();
    return PopupMenuButton<String>(
      icon: const Icon(Icons.language_rounded),
      tooltip: localization.t('common.selectLanguage'),
      onSelected: (code) => context.read<FarmerLocalizationController>().setLanguage(code),
      itemBuilder: (context) => localization.languageOptions
          .map(
            (option) => CheckedPopupMenuItem<String>(
              value: option.code,
              checked: localization.languageCode == option.code,
              child: Text('${option.label} · ${option.name}'),
            ),
          )
          .toList(growable: false),
    );
  }
}

/// Status pill (APPROVED, COMPLETED, PENDING, etc.)
class StatusPill extends StatelessWidget {
  const StatusPill({super.key, required this.label, this.color});

  final String label;
  final Color? color;

  Color get _resolvedColor {
    if (color != null) return color!;
    switch (label.toUpperCase()) {
      case 'APPROVED':
      case 'COMPLETED':
      case 'VERIFIED':
      case 'PAID':
        return AgroColors.success;
      case 'ISSUED':
      case 'PROCESSING':
      case 'PENDING':
        return AgroColors.pending;
      case 'REDEEMED':
      case 'IN STORAGE':
        return AgroColors.textSecondary;
      default:
        return AgroColors.textSecondary;
    }
  }

  @override
  Widget build(BuildContext context) {
    final localization = context.watch<FarmerLocalizationController>();
    final c = _resolvedColor;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: c.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: c.withValues(alpha: 0.3)),
      ),
      child: Text(
        localization.statusLabel(label),
        style: TextStyle(
          color: c,
          fontSize: 11,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

/// "Hear this" / "Listen" button with speaker icon (golden outlined).
class HearThisButton extends StatefulWidget {
  const HearThisButton({
    super.key,
    required this.label,
    this.onTap,
    this.text,
  });

  final String label;
  final VoidCallback? onTap;
  final String? text;

  @override
  State<HearThisButton> createState() => _HearThisButtonState();
}

class _HearThisButtonState extends State<HearThisButton> {
  bool _isSpeaking = false;

  Future<void> _handleTap() async {
    if (widget.onTap != null) {
      widget.onTap!();
      return;
    }

    if (widget.text == null || widget.text!.isEmpty) {
      return;
    }

    setState(() => _isSpeaking = true);
    
    try {
      final tts = TtsService();
      if (tts.isSpeaking) {
        await tts.stop();
      } else {
        await tts.speak(widget.text!);
      }
    } finally {
      // Wait a bit before resetting state to show feedback
      await Future.delayed(const Duration(milliseconds: 300));
      if (mounted) {
        setState(() => _isSpeaking = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) => OutlinedButton.icon(
      onPressed: _handleTap,
      icon: Icon(
        _isSpeaking ? Icons.volume_off_rounded : Icons.volume_up_rounded,
        color: AgroColors.golden,
      ),
      label: Text(widget.label, style: const TextStyle(color: AgroColors.golden)),
      style: OutlinedButton.styleFrom(
        side: const BorderSide(color: AgroColors.goldenBorder),
        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 10),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
      ),
    );
}

/// Section header row.
class SectionHeader extends StatelessWidget {
  const SectionHeader({super.key, required this.title, this.trailing});

  final String title;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.only(bottom: 12, top: 4),
      child: Row(
        children: [
          Text(
            title,
            style: const TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w700,
              color: AgroColors.textPrimary,
            ),
          ),
          const Spacer(),
          if (trailing != null) trailing!,
        ],
      ),
    );
}

/// Label + value row used on detail screens (e.g. Payment Receipt).
class DetailRow extends StatelessWidget {
  const DetailRow({super.key, required this.label, required this.value, this.valueStyle});

  final String label;
  final String value;
  final TextStyle? valueStyle;

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 120,
            child: Text(
              label,
              style: const TextStyle(
                color: AgroColors.textSecondary,
                fontSize: 14,
              ),
            ),
          ),
          Expanded(
            child: Text(
              value,
              textAlign: TextAlign.end,
              style: valueStyle ??
                  const TextStyle(
                    fontWeight: FontWeight.w600,
                    fontSize: 14,
                    color: AgroColors.textPrimary,
                  ),
            ),
          ),
        ],
      ),
    );
}
