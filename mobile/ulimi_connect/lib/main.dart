import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:provider/provider.dart';

import 'core/api_client.dart';
import 'core/api_url_service.dart';
import 'core/farmer_app_controller.dart';
import 'core/l10n/farmer_localization.dart';
import 'core/secure_local_store.dart';
import 'core/theme.dart';
import 'features/auth/change_password_screen.dart';
import 'features/auth/farmer_login_screen.dart';
import 'features/auth/onboarding_screen.dart';
import 'features/auth/waiting_for_approval_screen.dart';
import 'features/cropguard/screens/cropguard_history_screen.dart';
import 'features/deliveries/deliveries_screen.dart';
import 'features/market/market_prices_screen.dart';
import 'features/marketplace/market_screen.dart';
import 'features/nominees/screens/nominees_screen.dart';
import 'features/notifications/notifications_screen.dart';
import 'features/payments/payments_list_screen.dart';
import 'features/profile/screens/farmer_id_screen.dart';
import 'features/profile/screens/cooperative_screen.dart';
import 'features/profile/screens/farmer_score_screen.dart';
import 'features/profile/screens/group_payment_report_screen.dart';
import 'features/settings/settings_screen.dart';

const _disableFarmerLoginScreen = false;

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final apiUrl = await ApiUrlService.getApiUrl();
  debugPrint('[UlimiConnect] Starting farmer app with API URL: $apiUrl');

  final localizationController = FarmerLocalizationController();
  await localizationController.load();

  runApp(
    UlimiConnectApp(
      apiUrl: apiUrl,
      localizationController: localizationController,
    ),
  );
}

class UlimiConnectApp extends StatelessWidget {
  const UlimiConnectApp({
    super.key,
    required this.apiUrl,
    required this.localizationController,
  });

  final String apiUrl;
  final FarmerLocalizationController localizationController;

  @override
  Widget build(BuildContext context) {
    final apiClient = ApiClient(baseUrl: apiUrl);
    final secureStore = SecureLocalStore();

    return ChangeNotifierProvider.value(
      value: localizationController,
      child: MultiProvider(
        providers: [
          ChangeNotifierProvider(
            create: (_) => FarmerAppController(
              apiClient: apiClient,
              localStore: secureStore,
            )..initialize(),
          ),
        ],
        child: Builder(
          builder: (context) {
            final localization = context.watch<FarmerLocalizationController>();
            return MaterialApp(
              debugShowCheckedModeBanner: false,
              title: localization.t('login.appName'),
              theme: agroTheme(),
              locale: localization.locale,
              // App translations include languages Flutter does not ship.
              // Let MaterialApp fall back to English for its built-in controls.
              supportedLocales: localization.supportedLocales.where(
                (locale) =>
                    GlobalMaterialLocalizations.delegate.isSupported(locale) &&
                    GlobalCupertinoLocalizations.delegate.isSupported(locale) &&
                    GlobalWidgetsLocalizations.delegate.isSupported(locale),
              ),
              localizationsDelegates: const [
                GlobalMaterialLocalizations.delegate,
                GlobalWidgetsLocalizations.delegate,
                GlobalCupertinoLocalizations.delegate,
              ],
              home: const _AppGate(),
            );
          },
        ),
      ),
    );
  }
}

class _AppGate extends StatefulWidget {
  const _AppGate();

  @override
  State<_AppGate> createState() => _AppGateState();
}

class _AppGateState extends State<_AppGate> {
  bool _onboarded = true;

  @override
  Widget build(BuildContext context) {
    final ctrl = context.watch<FarmerAppController>();

    if (!ctrl.initialized) {
      return const Scaffold(body: Center(child: CircularProgressIndicator()));
    }

    if (ctrl.mustChangePassword) {
      return ChangePasswordScreen(onPasswordChanged: ctrl.loadProfile);
    }

    if (!_disableFarmerLoginScreen && !ctrl.hasSession) {
      return FarmerLoginScreen(onAuthenticated: ctrl.loadProfile);
    }

    if (ctrl.hasSession) {
      if (ctrl.user?['role'] == 'buyer') {
        return const MarketScreen(board: Board.buyer);
      }
      if (ctrl.user?['role'] == 'driver') {
        return const DriverDeliveriesScreen();
      }
      if (ctrl.profile != null && !ctrl.isApproved) {
        return WaitingForApprovalScreen(
          onRefresh: ctrl.loadProfile,
          onSignOut: () => ctrl.signOut(),
        );
      }
    }

    if (!_onboarded) {
      return OnboardingScreen(onComplete: () => setState(() => _onboarded = true));
    }

    return const FarmerShell();
  }
}

class FarmerShell extends StatefulWidget {
  const FarmerShell({super.key});

  @override
  State<FarmerShell> createState() => _FarmerShellState();
}

class _FarmerShellState extends State<FarmerShell> {
  int _index = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<FarmerAppController>().loadProfile();
    });
  }

  @override
  Widget build(BuildContext context) {
    final localization = context.watch<FarmerLocalizationController>();

    final pages = [
      const _ProfileHubScreen(),
      const PaymentsListScreen(),
      const CropGuardHistoryScreen(),
      if (_index == 3) const DeliveriesScreen() else const SizedBox.shrink(),
    ];

    return Scaffold(
      extendBody: true,
      body: IndexedStack(index: _index, children: pages),
      bottomNavigationBar: SafeArea(
        child: Container(
          margin: const EdgeInsets.only(left: 24, right: 24, bottom: 24),
          height: 64,
          decoration: BoxDecoration(
            color: AgroColors.primaryDark,
            borderRadius: BorderRadius.circular(32),
            boxShadow: [
              BoxShadow(
                color: AgroColors.primaryDark.withValues(alpha: 0.25),
                blurRadius: 24,
                offset: const Offset(0, 12),
              ),
            ],
          ),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceEvenly,
            children: [
              _buildNavItem(0, Icons.person_rounded, Icons.person_outline_rounded, localization.t('shell.profile')),
              _buildNavItem(1, Icons.account_balance_wallet_rounded, Icons.account_balance_wallet_outlined, localization.t('shell.payments')),
              _buildNavItem(2, Icons.eco_rounded, Icons.eco_outlined, localization.t('shell.cropGuard')),
              _buildNavItem(3, Icons.local_shipping_rounded, Icons.local_shipping_outlined, 'Deliveries'),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildNavItem(int index, IconData selectedIcon, IconData unselectedIcon, String label) {
    final isSelected = _index == index;

    return GestureDetector(
      onTap: () => setState(() => _index = index),
      behavior: HitTestBehavior.opaque,
      child: SizedBox(
        width: 64,
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            AnimatedSwitcher(
              duration: const Duration(milliseconds: 300),
              switchInCurve: Curves.easeOutBack,
              switchOutCurve: Curves.easeIn,
              transitionBuilder: (child, anim) => ScaleTransition(scale: anim, child: child),
              child: Icon(
                isSelected ? selectedIcon : unselectedIcon,
                key: ValueKey<bool>(isSelected),
                color: isSelected ? AgroColors.golden : Colors.white54,
                size: 26,
              ),
            ),
            const SizedBox(height: 4),
            AnimatedContainer(
              duration: const Duration(milliseconds: 300),
              curve: Curves.easeOut,
              height: 4,
              width: isSelected ? 4 : 0,
              decoration: BoxDecoration(
                color: AgroColors.golden,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Profile hub — reads real farmer profile from controller.
class _ProfileHubScreen extends StatelessWidget {
  const _ProfileHubScreen();

  @override
  Widget build(BuildContext context) {
    final localization = context.watch<FarmerLocalizationController>();
    final ctrl = context.watch<FarmerAppController>();
    final p = ctrl.profile ?? {};

    final firstName = p['first_name']?.toString() ?? p['firstName']?.toString() ?? '';
    final lastName = p['last_name']?.toString() ?? '';
    final fullName = '$firstName $lastName'.trim();
    final displayName = fullName.isNotEmpty ? fullName : localization.t('profile.loading');
    final camp = p['camp_extension']?.toString() ?? p['camp']?.toString() ?? '';
    final district = p['district']?.toString() ?? '';
    final location = [camp, district].where((s) => s.isNotEmpty).join(' · ');
    final status = p['verification_status']?.toString().toUpperCase() ?? 'PENDING';
    final reference = p['farmerId']?.toString() ?? p['farmer_id_display']?.toString() ?? p['reference']?.toString() ?? p['id']?.toString() ?? '—';
    final primaryCrop = p['primary_crop']?.toString() ?? '—';
    final phone = p['phone_number']?.toString() ?? '—';

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(localization.t('profile.title')),
            Text(
              localization.t('login.appName'),
              style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w400),
            ),
          ],
        ),
        actions: [
          IconButton(
            onPressed: () => Navigator.of(context).push(
              MaterialPageRoute(builder: (_) => const NotificationsScreen()),
            ),
            icon: const Badge(
              label: Text('!'),
              child: Icon(Icons.notifications_none_rounded),
            ),
          ),
          const LanguageMenuButton(),
          const SizedBox(width: 8),
        ],
      ),
      body: ctrl.profileLoading && p.isEmpty
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: ctrl.loadProfile,
              child: ListView(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 100),
                children: [
                  Container(
                    padding: const EdgeInsets.all(18),
                    decoration: BoxDecoration(
                      color: AgroColors.primary,
                      borderRadius: BorderRadius.circular(18),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          displayName,
                          style: const TextStyle(
                            fontSize: 24,
                            fontWeight: FontWeight.w800,
                            color: Colors.white,
                          ),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          location.isNotEmpty ? location : localization.t('profile.fetchingLocation'),
                          style: const TextStyle(color: Colors.white70),
                        ),
                        const SizedBox(height: 12),
                        StatusPill(label: status, color: Colors.white),
                      ],
                    ),
                  ),
                  const SizedBox(height: 18),
                  SectionHeader(title: localization.t('profile.quickAccess')),
                  _HubTile(
                    icon: Icons.show_chart_rounded,
                    title: localization.t('profile.marketPrices'),
                    subtitle: localization.t('profile.marketPricesSubtitle'),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(builder: (_) => const MarketPricesScreen()),
                    ),
                  ),
                  _HubTile(
                    icon: Icons.storefront_outlined,
                    title: 'Sell produce',
                    subtitle: 'List your harvest or manage current listings',
                    onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const MarketScreen(board: Board.farmer))),
                  ),
                  _HubTile(
                    icon: Icons.price_check_rounded,
                    title: 'Buyer offers',
                    subtitle: 'Compare what you keep after transport',
                    onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const MarketScreen(board: Board.farmer, offers: true))),
                  ),
                  _HubTile(
                    icon: Icons.local_shipping_outlined,
                    title: 'Request transport',
                    subtitle: 'Arrange a pickup for a separate trip',
                    onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const TransportRequestScreen())),
                  ),
                  _HubTile(
                    icon: Icons.route_outlined,
                    title: 'Track deliveries',
                    subtitle: 'See collection dates, drivers and trip status',
                    onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const DeliveriesScreen())),
                  ),
                  _HubTile(
                    icon: Icons.group_add_outlined,
                    title: localization.t('profile.nomineeTeam'),
                    subtitle: localization.t('profile.manageNominees'),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(builder: (_) => const NomineesScreen()),
                    ),
                  ),
                  _HubTile(
                    icon: Icons.score_rounded,
                    title: localization.t('profile.farmerScore'),
                    subtitle: p['farmerscore_band']?.toString().isNotEmpty ?? false
                        ? 'Band: ${p['farmerscore_band']} · Value: ${p['farmerscore_value'] ?? '—'}'
                        : localization.t('profile.viewCreditScore'),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(builder: (_) => const FarmerScoreScreen()),
                    ),
                  ),
                  _HubTile(
                    icon: Icons.badge_outlined,
                    title: localization.t('profile.farmerId'),
                    subtitle: localization.t('profile.farmerIdSubtitle'),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) => FarmerIdScreen(
                          name: displayName,
                          nrc: p['nrc_number']?.toString() ?? p['nrc']?.toString() ?? '',
                          camp: camp,
                          district: district,
                          isVerified: status == 'VERIFIED',
                          reference: reference,
                          farmerUuid: ctrl.farmerUuid ?? '',
                          baseUrl: ctrl.api.baseUrl,
                          accessToken: ctrl.accessToken ?? '',
                        ),
                      ),
                    ),
                  ),
                  _HubTile(
                    icon: Icons.groups_outlined,
                    title: localization.t('profile.cooperativeMembers'),
                    subtitle: localization.t('profile.cooperativeMembersSubtitle'),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(builder: (_) => const CooperativeScreen()),
                    ),
                  ),
                  _HubTile(
                    icon: Icons.picture_as_pdf_outlined,
                    title: localization.t('profile.groupPaymentReport'),
                    subtitle: localization.t('profile.groupPaymentReportSubtitle'),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(builder: (_) => const GroupPaymentReportScreen()),
                    ),
                  ),
                  _HubTile(
                    icon: Icons.settings_outlined,
                    title: localization.t('profile.settingsAccount'),
                    subtitle: localization.t('profile.settingsAccountSubtitle'),
                    onTap: () => Navigator.of(context).push(
                      MaterialPageRoute(builder: (_) => const SettingsScreen()),
                    ),
                  ),
                  const SizedBox(height: 18),
                  SectionHeader(title: localization.t('profile.summary')),
                  _SummaryCard(title: localization.t('profile.farmerReference'), value: reference),
                  const SizedBox(height: 10),
                  _SummaryCard(title: localization.t('profile.primaryCrop'), value: primaryCrop),
                  const SizedBox(height: 10),
                  _SummaryCard(title: localization.t('profile.mobileMoney'), value: phone),
                ],
              ),
            ),
    );
  }
}

class _HubTile extends StatelessWidget {
  const _HubTile({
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
        padding: const EdgeInsets.only(bottom: 12),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(16),
          child: Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: AgroColors.cardBorder),
            ),
            child: Row(
              children: [
                Container(
                  width: 48,
                  height: 48,
                  decoration: BoxDecoration(
                    color: AgroColors.primaryLight,
                    borderRadius: BorderRadius.circular(14),
                  ),
                  child: Icon(icon, color: AgroColors.primary),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        style: const TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w700,
                          color: AgroColors.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        subtitle,
                        style: const TextStyle(
                          color: AgroColors.textSecondary,
                          fontSize: 13,
                        ),
                      ),
                    ],
                  ),
                ),
                const Icon(Icons.chevron_right_rounded, color: AgroColors.textSecondary),
              ],
            ),
          ),
        ),
      );
}

class _SummaryCard extends StatelessWidget {
  const _SummaryCard({required this.title, required this.value});

  final String title;
  final String value;

  @override
  Widget build(BuildContext context) => Container(
        width: double.infinity,
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: AgroColors.cardBorder),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: const TextStyle(fontSize: 12, color: AgroColors.textSecondary),
            ),
            const SizedBox(height: 6),
            Text(
              value,
              style: const TextStyle(
                fontSize: 18,
                fontWeight: FontWeight.w700,
                color: AgroColors.textPrimary,
              ),
            ),
          ],
        ),
      );
}
