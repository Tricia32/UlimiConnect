import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/farmer_app_controller.dart';
import '../../core/theme.dart';
import '../../core/tts_service.dart';

/// Payment Receipt detail screen — reads real data from payment map.
class PaymentReceiptScreen extends StatefulWidget {
  const PaymentReceiptScreen({super.key, required this.payment});

  final Map<String, dynamic> payment;

  @override
  State<PaymentReceiptScreen> createState() => _PaymentReceiptScreenState();
}

class _PaymentReceiptScreenState extends State<PaymentReceiptScreen> {
  bool _verifying = false;
  bool _verified = false;
  bool _verifyFailed = false;
  String? _verifiedHash;
  String? _polygonscanUrl;

  Color _providerColor(String p) {
    final lc = p.toLowerCase();
    if (lc.contains('mtn')) return AgroColors.mtnYellow;
    if (lc.contains('airtel')) return AgroColors.airtelRed;
    return AgroColors.bankBlue;
  }

  String _providerIcon(String p) {
    final lc = p.toLowerCase();
    if (lc.contains('mtn')) return 'M';
    if (lc.contains('airtel')) return 'A';
    return 'B';
  }

  Future<void> _verifyOnChain() async {
    final txHash =
        widget.payment['blockchain_hash']?.toString() ?? widget.payment['tx_hash']?.toString();
    if (txHash == null || txHash.isEmpty) return;

    setState(() {
      _verifying = true;
      _verifyFailed = false;
    });

    try {
      final controller = context.read<FarmerAppController>();
      final result = await controller.verifyBlockchain(txHash);
      if (!mounted) return;

      final verified = result?['verified'] == true || result?['status'] == 'confirmed';
      setState(() {
        _verifying = false;
        _verified = verified;
        _verifyFailed = !verified;
        _verifiedHash = result?['block_hash']?.toString() ?? result?['hash']?.toString();
        _polygonscanUrl = result?['polygonscan_url']?.toString();
      });
    } on Exception {
      if (!mounted) return;
      setState(() {
        _verifying = false;
        _verifyFailed = true;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final p = widget.payment;
    final amount = 'ZMW ${p['amount']?.toString() ?? '0'}';
    final status = p['status']?.toString().toUpperCase() ?? 'UNKNOWN';
    final provider = p['payment_method']?.toString() ?? 'Unknown';
    final date = p['created_at']?.toString() ?? p['date']?.toString() ?? '';
    final reference =
        p['reference']?.toString() ?? p['id']?.toString() ?? '-';
    final description = p['description']?.toString() ?? '';
    final phone = p['phone_number']?.toString() ?? '';
    final blockHash = _verifiedHash ?? p['blockchain_hash']?.toString();

    return Scaffold(
      appBar: agroAppBar(
        context,
        'Payment Receipt',
        actions: [
          IconButton(onPressed: () {}, icon: const Icon(Icons.share_rounded)),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 32),
        children: [
          const SizedBox(height: 24),

          // Amount
          Center(
            child: Text(amount,
                style: const TextStyle(
                    fontSize: 36,
                    fontWeight: FontWeight.w800,
                    color: AgroColors.success,),),
          ),
          const SizedBox(height: 10),
          Center(child: StatusPill(label: status)),
          const SizedBox(height: 10),

          // Provider
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Container(
                width: 24,
                height: 24,
                decoration: BoxDecoration(
                    shape: BoxShape.circle, color: _providerColor(provider),),
                child: Center(
                    child: Text(_providerIcon(provider),
                        style: const TextStyle(
                            color: Colors.white,
                            fontSize: 12,
                            fontWeight: FontWeight.w800,),),),
              ),
              const SizedBox(width: 8),
              Text(provider,
                  style: const TextStyle(
                      fontSize: 14, color: AgroColors.textSecondary,),),
            ],
          ),

          const SizedBox(height: 28),

          // Details table
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: AgroColors.cardBorder),
            ),
            child: Column(
              children: [
                DetailRow(label: 'Date', value: date),
                const Divider(height: 1),
                DetailRow(label: 'Reference', value: reference),
                if (description.isNotEmpty) ...[
                  const Divider(height: 1),
                  DetailRow(label: 'For', value: description),
                ],
                if (phone.isNotEmpty) ...[
                  const Divider(height: 1),
                  DetailRow(label: 'Payment to', value: phone),
                ],
              ],
            ),
          ),

          const SizedBox(height: 16),

          // Blockchain verification
          if (blockHash != null && blockHash.isNotEmpty)
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: _verified
                    ? AgroColors.successBright.withValues(alpha: 0.08)
                    : _verifyFailed
                        ? AgroColors.error.withValues(alpha: 0.06)
                        : AgroColors.primaryLight,
                borderRadius: BorderRadius.circular(16),
                border: Border.all(
                  color: _verified
                      ? AgroColors.successBright.withValues(alpha: 0.2)
                      : _verifyFailed
                          ? AgroColors.error.withValues(alpha: 0.15)
                          : AgroColors.cardBorder,
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(
                        _verified
                            ? Icons.verified_rounded
                            : _verifyFailed
                                ? Icons.error_outline_rounded
                                : Icons.link_rounded,
                        color: _verified
                            ? AgroColors.successBright
                            : _verifyFailed
                                ? AgroColors.error
                                : AgroColors.success,
                        size: 22,
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          _verified
                              ? 'Verified on Blockchain'
                              : _verifyFailed
                                  ? 'Verification failed'
                                  : 'Blockchain- anchored',
                          style: TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w700,
                            color: _verified
                                ? AgroColors.successBright
                                : AgroColors.textPrimary,
                          ),
                        ),
                      ),
                      if (!_verified && !_verifyFailed)
                        _verifying
                            ? const SizedBox(
                                width: 20,
                                height: 20,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            : TextButton(
                                onPressed: _verifyOnChain,
                                style: TextButton.styleFrom(
                                  foregroundColor: AgroColors.primary,
                                  padding: const EdgeInsets.symmetric(
                                      horizontal: 12, vertical: 6,),
                                ),
                                child: const Text('Verify',
                                    style: TextStyle(
                                        fontWeight: FontWeight.w700,
                                        fontSize: 13,),),
                              ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Hash: ${blockHash.length > 16 ? '${blockHash.substring(0, 16)}...' : blockHash}',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w500,
                      color: _verified
                          ? AgroColors.successBright
                          : AgroColors.textSecondary,
                      fontFamily: 'monospace',
                    ),
                  ),
                  if (_polygonscanUrl != null && _polygonscanUrl!.isNotEmpty) ...[
                    const SizedBox(height: 8),
                    InkWell(
                      onTap: () {
                        // On-chain reference — copy to clipboard
                      },
                      child: const Row(
                        children: [
                          Icon(Icons.open_in_new_rounded,
                              color: AgroColors.primary, size: 14,),
                          SizedBox(width: 4),
                          Text(
                            'View on Polygon',
                            style: TextStyle(
                              color: AgroColors.primary,
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              decoration: TextDecoration.underline,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ],
                ],
              ),
            ),

          const SizedBox(height: 20),

          SizedBox(
            width: double.infinity,
            child: HearThisButton(
              label: 'Hear this receipt read aloud',
              onTap: () => speakPaymentReceipt(
                amount: amount,
                date: date,
                method: provider,
                reference: reference,
              ),
            ),
          ),
          const SizedBox(height: 12),
          SizedBox(
            width: double.infinity,
            child: OutlinedButton(
                onPressed: () {}, child: const Text('Share Receipt'),),
          ),
        ],
      ),
    );
  }
}
