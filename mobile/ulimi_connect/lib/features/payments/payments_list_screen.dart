import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/farmer_app_controller.dart';
import '../../core/l10n/farmer_localization.dart';
import '../../core/theme.dart';
import 'payment_receipt_screen.dart';

/// My Payments list — fetches from /api/v1/farmers/me/payments/.
class PaymentsListScreen extends StatefulWidget {
  const PaymentsListScreen({super.key});

  @override
  State<PaymentsListScreen> createState() => _PaymentsListScreenState();
}

class _PaymentsListScreenState extends State<PaymentsListScreen> {
  List<Map<String, dynamic>> _payments = [];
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
      final data = await context.read<FarmerAppController>().fetchPayments();
      if (!mounted) return;
      setState(() {
        _payments = data;
        _loading = false;
      });
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] PaymentsListScreen load failed: $e');
      if (!mounted) return;
      setState(() {
        _error = 'Could not load payments';
        _loading = false;
      });
    }
  }

  String _totalReceived() {
    double sum = 0;
    for (final p in _payments) {
      final amt = double.tryParse(p['amount']?.toString() ?? '0') ?? 0;
      sum += amt;
    }
    return 'ZMW ${sum.toStringAsFixed(0).replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+(?!\d))'), (m) => '${m[1]},')}';
  }

  Color _providerColor(String provider) {
    final lc = provider.toLowerCase();
    if (lc.contains('mtn')) return AgroColors.mtnYellow;
    if (lc.contains('airtel')) return AgroColors.airtelRed;
    return AgroColors.bankBlue;
  }

  String _providerIcon(String provider) {
    final lc = provider.toLowerCase();
    if (lc.contains('mtn')) return 'M';
    if (lc.contains('airtel')) return 'A';
    return 'B';
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: agroAppBar(context, context.watch<FarmerLocalizationController>().t('payments.title')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(
                  child: Column(mainAxisSize: MainAxisSize.min, children: [
                    Text(_error!,
                        style:
                            const TextStyle(color: AgroColors.textSecondary),),
                    const SizedBox(height: 12),
            FilledButton(onPressed: _fetch, child: Text(context.watch<FarmerLocalizationController>().t('common.retry'))),
                  ],),)
              : RefreshIndicator(
                  onRefresh: _fetch,
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 100),
                    children: [
                      // Total summary
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(20),
                        decoration: BoxDecoration(
                          color: AgroColors.appBarGreen,
                          borderRadius: BorderRadius.circular(16),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(context.watch<FarmerLocalizationController>().t('payments.totalReceived'),
                                style: TextStyle(
                                    fontSize: 13,
                                    color: Colors.white.withValues(alpha: 0.8),),),
                            const SizedBox(height: 4),
                            Text(_totalReceived(),
                                style: const TextStyle(
                                    fontSize: 32,
                                    fontWeight: FontWeight.w800,
                                    color: Colors.white,),),
                            const SizedBox(height: 4),
                            Text(context.watch<FarmerLocalizationController>().t('payments.count', args: {'value': _payments.length.toString()}),
                                style: TextStyle(
                                    fontSize: 13,
                                    color: Colors.white.withValues(alpha: 0.7),),),
                          ],
                        ),
                      ),
                      const SizedBox(height: 20),

                      // Timeline
                      ...List.generate(_payments.length, (i) {
                        final p = _payments[i];
                        final amount =
                            'ZMW ${p['amount']?.toString() ?? '0'}';
                        final createdAt = p['created_at']?.toString() ?? '';
                        final date = createdAt.isNotEmpty
                          ? createdAt.substring(
                            0,
                            createdAt.length > 10 ? 10 : createdAt.length,
                            )
                          : (p['date']?.toString() ?? '');
                        final provider =
                            p['payment_method']?.toString() ?? 'Unknown';
                        final status =
                            p['status']?.toString().toUpperCase() ?? 'UNKNOWN';
                        final isLast = i == _payments.length - 1;
                        final isCompleted = status == 'COMPLETED';
                        final dotColor =
                            isCompleted ? AgroColors.success : AgroColors.warning;

                        return IntrinsicHeight(
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              SizedBox(
                                width: 24,
                                child: Column(children: [
                                  const SizedBox(height: 8),
                                  Container(
                                      width: 12,
                                      height: 12,
                                      decoration: BoxDecoration(
                                          shape: BoxShape.circle,
                                          color: dotColor,),),
                                  if (!isLast)
                                    Expanded(
                                        child: Container(
                                            width: 2,
                                            color: AgroColors.divider,),),
                                ],),
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Padding(
                                  padding: const EdgeInsets.only(bottom: 16),
                                  child: GestureDetector(
                                    onTap: () => Navigator.of(context).push(
                                      MaterialPageRoute(
                                          builder: (_) =>
                                              PaymentReceiptScreen(payment: p),),
                                    ),
                                    child: Container(
                                      padding: const EdgeInsets.all(16),
                                      decoration: BoxDecoration(
                                        color: Colors.white,
                                        borderRadius:
                                            BorderRadius.circular(14),
                                        border: Border.all(
                                            color: AgroColors.cardBorder,),
                                      ),
                                      child: Column(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.start,
                                        children: [
                                          Wrap(
                                            spacing: 10,
                                            runSpacing: 8,
                                            crossAxisAlignment:
                                                WrapCrossAlignment.center,
                                            children: [
                                              Text(amount,
                                                  style: const TextStyle(
                                                      fontSize: 20,
                                                      fontWeight:
                                                          FontWeight.w800,
                                                      color: AgroColors
                                                          .textPrimary,),),
                                              StatusPill(label: status),
                                            ],
                                          ),
                                          const SizedBox(height: 8),
                                          Wrap(
                                            spacing: 8,
                                            runSpacing: 6,
                                            crossAxisAlignment:
                                                WrapCrossAlignment.center,
                                            children: [
                                              Text(date,
                                                  style: const TextStyle(
                                                      fontSize: 13,
                                                      color: AgroColors
                                                          .textSecondary,),),
                                              Container(
                                                width: 20,
                                                height: 20,
                                                decoration: BoxDecoration(
                                                    shape: BoxShape.circle,
                                                    color: _providerColor(
                                                        provider,),),
                                                child: Center(
                                                    child: Text(
                                                        _providerIcon(
                                                            provider,),
                                                        style: const TextStyle(
                                                            color:
                                                                Colors.white,
                                                            fontSize: 10,
                                                            fontWeight:
                                                                FontWeight
                                                                    .w800,),),),
                                              ),
                                              Text(provider,
                                                  style: const TextStyle(
                                                      fontSize: 13,
                                                      color: AgroColors
                                                          .textSecondary,),),
                                            ],
                                          ),
                                          const SizedBox(height: 8),
                                            Text('${context.watch<FarmerLocalizationController>().t('common.view')} →',
                                              style: const TextStyle(
                                                  fontSize: 14,
                                                  fontWeight: FontWeight.w600,
                                                  color: AgroColors.primary,),),
                                        ],
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                            ],
                          ),
                        );
                      }),
                      if (_payments.isEmpty)
                        Center(
                            child: Padding(
                          padding: const EdgeInsets.only(top: 40),
                          child: Text(context.watch<FarmerLocalizationController>().t('payments.noPayments'),
                              style: const TextStyle(
                                  color: AgroColors.textSecondary,),),
                        ),),
                    ],
                  ),
                ),
    );
}
