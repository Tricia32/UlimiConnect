import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/farmer_app_controller.dart';
import '../../core/l10n/farmer_localization.dart';
import '../../core/theme.dart';

/// Notifications screen — fetches from /api/v1/notifications/logs/.
class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  List<Map<String, dynamic>> _notifications = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _fetch();
  }

  Future<void> _fetch() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final data =
          await context.read<FarmerAppController>().fetchNotifications();
      if (!mounted) return;
      setState(() {
        _notifications = data;
        _loading = false;
      });
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] NotificationsScreen load failed: $e');
      if (!mounted) return;
      setState(() {
        _error = 'Could not load notifications';
        _loading = false;
      });
    }
  }

  IconData _iconFor(String type) {
    final t = type.toLowerCase();
    if (t.contains('payment')) return Icons.account_balance_wallet_rounded;
    if (t.contains('crop') || t.contains('guard') || t.contains('alert')) {
      return Icons.eco_rounded;
    }
    if (t.contains('verif')) return Icons.verified_rounded;
    if (t.contains('announce')) {
      return Icons.campaign_rounded;
    }
    return Icons.notifications_rounded;
  }

  Color _tintFor(String type) {
    final t = type.toLowerCase();
    if (t.contains('payment')) return AgroColors.success;
    if (t.contains('crop') || t.contains('guard') || t.contains('alert')) {
      return AgroColors.warning;
    }
    if (t.contains('verif')) return AgroColors.success;
    return AgroColors.golden;
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: agroAppBar(context, context.watch<FarmerLocalizationController>().t('notifications.title')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(
                  child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(_error!,
                            style: const TextStyle(
                                color: AgroColors.textSecondary,),),
                        const SizedBox(height: 12),
                        FilledButton(
                          onPressed: _fetch, child: Text(context.watch<FarmerLocalizationController>().t('notifications.retry')),),
                      ],),)
              : RefreshIndicator(
                  onRefresh: _fetch,
                  child: _notifications.isEmpty
                      ? ListView(children: [
                          SizedBox(height: 80),
                          Center(
                              child: Icon(
                                  Icons.notifications_off_outlined,
                                  size: 56,
                                  color: AgroColors.textSecondary,),),
                          SizedBox(height: 12),
                          Center(
                          child: Text(context.watch<FarmerLocalizationController>().t('notifications.empty'),
                          style: const TextStyle(
                                      fontSize: 15,
                                      color:
                                          AgroColors.textSecondary,),),),
                      ],)
                      : ListView.builder(
                          padding: const EdgeInsets.fromLTRB(
                              16, 12, 16, 32,),
                          itemCount: _notifications.length,
                          itemBuilder: (_, i) {
                            final n = _notifications[i];
                            final type = n['notification_type']?.toString() ??
                                n['type']?.toString() ?? '';
                            final title = n['title']?.toString() ??
                              n['subject']?.toString() ?? context.watch<FarmerLocalizationController>().t('notifications.fallbackTitle');
                            final body = n['message']?.toString() ??
                                n['body']?.toString() ?? '';
                            final when = n['created_at']?.toString() ??
                                n['sent_at']?.toString() ?? '';
                            final isRead = n['read'] == true ||
                                n['is_read'] == true;
                            final icon = _iconFor(type);
                            final tint = _tintFor(type);

                            return Padding(
                              padding:
                                  const EdgeInsets.only(bottom: 10),
                              child: DecoratedBox(
                                decoration: BoxDecoration(
                                  color: Colors.white,
                                  borderRadius:
                                      BorderRadius.circular(14),
                                  border: Border.all(
                                    color: isRead
                                        ? AgroColors.cardBorder
                                        : tint.withAlpha(60),
                                  ),
                                ),
                                child: IntrinsicHeight(
                                  child: Row(children: [
                                    if (!isRead)
                                      Container(
                                        width: 4,
                                        decoration: BoxDecoration(
                                          color: tint,
                                          borderRadius:
                                              const BorderRadius.only(
                                            topLeft:
                                                Radius.circular(14),
                                            bottomLeft:
                                                Radius.circular(14),
                                          ),
                                        ),
                                      ),
                                    Expanded(
                                      child: Padding(
                                        padding: EdgeInsets.fromLTRB(
                                            isRead ? 16 : 12,
                                            14,
                                            14,
                                            14,),
                                        child: Row(
                                          crossAxisAlignment:
                                              CrossAxisAlignment
                                                  .start,
                                          children: [
                                            Container(
                                              width: 40,
                                              height: 40,
                                              decoration: BoxDecoration(
                                                color: tint
                                                    .withAlpha(25),
                                                borderRadius:
                                                    BorderRadius
                                                        .circular(
                                                            12,),
                                              ),
                                              child: Icon(icon,
                                                  color: tint,
                                                  size: 22,),
                                            ),
                                            const SizedBox(width: 12),
                                            Expanded(
                                              child: Column(
                                                crossAxisAlignment:
                                                    CrossAxisAlignment
                                                        .start,
                                                children: [
                                                  Text(title,
                                                      style: TextStyle(
                                                          fontSize:
                                                              15,
                                                          fontWeight:
                                                              isRead
                                                                  ? FontWeight.w600
                                                                  : FontWeight.w800,
                                                          color: AgroColors.textPrimary,),),
                                                  const SizedBox(
                                                      height: 4,),
                                                  Text(body,
                                                      style: const TextStyle(
                                                          fontSize:
                                                              13,
                                                          color: AgroColors.textSecondary,
                                                          height:
                                                              1.4,),),
                                                  const SizedBox(
                                                      height: 6,),
                                                  Text(when,
                                                      style: const TextStyle(
                                                          fontSize:
                                                              11,
                                                          color: AgroColors.textSecondary,),),
                                                ],
                                              ),
                                            ),
                                          ],
                                        ),
                                      ),
                                    ),
                                  ],),
                                ),
                              ),
                            );
                          },
                        ),
                ),
    );
}
