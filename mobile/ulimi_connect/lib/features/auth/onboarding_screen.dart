import 'package:flutter/material.dart';
import '../../core/theme.dart';

/// Onboarding / welcome carousel shown on first launch.
///
/// Three pages: Market Prices, Payments, CropGuard — each with an illustration
/// placeholder, bilingual title, description, "Hear this" TTS button,
/// and Skip / Next navigation.
class OnboardingScreen extends StatefulWidget {
  const OnboardingScreen({super.key, required this.onComplete});

  final VoidCallback onComplete;

  @override
  State<OnboardingScreen> createState() => _OnboardingScreenState();
}

class _OnboardingScreenState extends State<OnboardingScreen> {
  final PageController _ctrl = PageController();
  int _page = 0;

  static final _pages = [
    const _OnboardingPage(
      icon: Icons.show_chart_rounded,
      iconColor: AgroColors.primary,
      title: 'Market Prices',
      subtitle: 'Mitengo ya Msika',
      description:
          'See current crop prices so you know what your produce is worth before you sell.',
    ),
    const _OnboardingPage(
      icon: Icons.account_balance_wallet_rounded,
      iconColor: AgroColors.primary,
      title: 'Your Payments',
      subtitle: 'Malipiro Yanu',
      description:
          'See your payment history directly on your phone. Safe and transparent.',
    ),
    const _OnboardingPage(
      icon: Icons.eco_rounded,
      iconColor: AgroColors.primary,
      title: 'CropGuard',
      subtitle: 'Thanzi la Mbewu',
      description:
          'Scan a crop leaf with your camera to check for disease and get advice.',
    ),
  ];

  void _next() {
    if (_page < _pages.length - 1) {
      _ctrl.nextPage(duration: const Duration(milliseconds: 300), curve: Curves.ease);
    } else {
      widget.onComplete();
    }
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      backgroundColor: Colors.white,
      body: SafeArea(
        child: Column(
          children: [
            // ── Logo ──
            const Padding(
              padding: EdgeInsets.only(top: 24, bottom: 8),
              child: UlimiLogo(size: 56),
            ),
            // ── Page view ──
            Expanded(
              child: PageView.builder(
                controller: _ctrl,
                onPageChanged: (i) => setState(() => _page = i),
                itemCount: _pages.length,
                itemBuilder: (_, i) => _buildPage(_pages[i]),
              ),
            ),

            // ── Dots ──
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: List.generate(
                _pages.length,
                (i) => AnimatedContainer(
                  duration: const Duration(milliseconds: 250),
                  margin: const EdgeInsets.symmetric(horizontal: 4),
                  width: i == _page ? 10 : 8,
                  height: i == _page ? 10 : 8,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: i == _page ? AgroColors.primary : const Color(0xFFD9D9D9),
                  ),
                ),
              ),
            ),

            const SizedBox(height: 32),

            // ── Title + subtitle ──
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 28),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    _pages[_page].title,
                    style: const TextStyle(
                      fontSize: 26,
                      fontWeight: FontWeight.w800,
                      color: AgroColors.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    _pages[_page].subtitle,
                    style: TextStyle(
                      fontSize: 16,
                      fontStyle: FontStyle.italic,
                      color: AgroColors.golden.withValues(alpha: 0.9),
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Text(
                    _pages[_page].description,
                    style: const TextStyle(
                      fontSize: 15,
                      color: AgroColors.textSecondary,
                      height: 1.5,
                    ),
                  ),
                  const SizedBox(height: 20),

                  // ── Hear this ──
                  Center(
                    child: HearThisButton(
                      label: 'Hear this',
                      text: '${_pages[_page].title}. ${_pages[_page].subtitle}. ${_pages[_page].description}',
                    ),
                  ),
                ],
              ),
            ),

            const SizedBox(height: 28),

            // ── Bottom actions ──
            Padding(
              padding: const EdgeInsets.fromLTRB(28, 0, 28, 20),
              child: Row(
                children: [
                  TextButton(
                    onPressed: widget.onComplete,
                    child: const Text(
                      'Skip',
                      style: TextStyle(
                        color: AgroColors.textSecondary,
                        fontSize: 15,
                      ),
                    ),
                  ),
                  const Spacer(),
                  FilledButton(
                    onPressed: _next,
                    style: FilledButton.styleFrom(
                      padding: const EdgeInsets.symmetric(horizontal: 32, vertical: 14),
                    ),
                    child: Text(_page < _pages.length - 1 ? 'Next →' : 'Get Started →'),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );

  Widget _buildPage(_OnboardingPage page) => Padding(
      padding: const EdgeInsets.fromLTRB(40, 40, 40, 16),
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: AgroColors.primaryLight,
          borderRadius: BorderRadius.circular(24),
          border: Border.all(color: AgroColors.cardBorder),
        ),
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 72,
                height: 72,
                decoration: BoxDecoration(
                  color: AgroColors.primary.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(18),
                ),
                child: Icon(page.icon, size: 36, color: page.iconColor),
              ),
              const SizedBox(height: 16),
              Text(
                '${page.title} illustration',
                style: const TextStyle(
                  color: AgroColors.textSecondary,
                  fontSize: 13,
                ),
              ),
            ],
          ),
        ),
      ),
    );
}

class _OnboardingPage {
  const _OnboardingPage({
    required this.icon,
    required this.iconColor,
    required this.title,
    required this.subtitle,
    required this.description,
  });

  final IconData icon;
  final Color iconColor;
  final String title;
  final String subtitle;
  final String description;
}
