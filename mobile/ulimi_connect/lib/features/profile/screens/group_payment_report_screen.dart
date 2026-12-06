import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../../core/farmer_app_controller.dart';
import '../../../core/theme.dart';

/// Group Payment Report screen.
///
/// Fetches cooperative payment report from the API.
/// Shows cooperative summary, stats grid, payment table with member details,
/// and signature lines.
class GroupPaymentReportScreen extends StatefulWidget {
  const GroupPaymentReportScreen({super.key});

  @override
  State<GroupPaymentReportScreen> createState() =>
      _GroupPaymentReportScreenState();
}

class _GroupPaymentReportScreenState extends State<GroupPaymentReportScreen> {
  bool _loading = true;
  String? _error;
  Map<String, dynamic>? _data;
  bool _showAll = false;

  @override
  void initState() {
    super.initState();
    _loadData();
  }

  Future<void> _loadData() async {
    setState(() {
      _loading = true;
      _error = null;
    });

    final ctrl = context.read<FarmerAppController>();
    final result = await ctrl.fetchGroupPaymentReport();

    if (!mounted) return;

    if (result == null) {
      setState(() {
        _loading = false;
        _error = 'Could not load payment report. Pull down to retry.';
      });
    } else {
      setState(() {
        _loading = false;
        _data = result;
      });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: agroAppBar(
        context,
        'Group Payment Report',
        actions: [
          TextButton(
            onPressed: () {},
            child: const Text(
              'Export PDF',
              style: TextStyle(
                color: AgroColors.golden,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? _buildError()
              : _data == null
                  ? _buildEmpty()
                  : RefreshIndicator(
                      onRefresh: _loadData,
                      child: _buildReport(),
                    ),
    );

  Widget _buildReport() {
    final coop = _data!['cooperative'] as Map<String, dynamic>? ?? {};
    final stats = _data!['stats'] as Map<String, dynamic>? ?? {};
    final payments = (_data!['payments'] as List?)
            ?.whereType<Map<String, dynamic>>()
            .map(Map<String, dynamic>.from)
            .toList() ??
        [];
    final generatedDate = _data!['generatedDate']?.toString() ?? '';
    final coopName = coop['name']?.toString() ?? 'Cooperative';
    final regNumber = coop['registrationNumber']?.toString() ?? '';
    final totalMembers = stats['members']?.toString() ?? '0';
    final totalPayments = _formatNumber(stats['totalPaymentsZmw']);

    final displayPayments =
        _showAll ? payments : payments.take(5).toList();

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 32),
      children: [
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: AgroColors.cardBorder),
          ),
          child: Column(
            children: [
              Text(
                coopName.toUpperCase(),
                style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w800,
                  letterSpacing: 0.5,
                  color: AgroColors.textPrimary,
                ),
                textAlign: TextAlign.center,
              ),
              if (regNumber.isNotEmpty)
                Text(
                  'Registration: $regNumber',
                  style: const TextStyle(
                    fontSize: 12,
                    color: AgroColors.textSecondary,
                    fontFamily: 'monospace',
                  ),
                ),
              if (generatedDate.isNotEmpty)
                Text(
                  'Generated: $generatedDate',
                  style: const TextStyle(
                    fontSize: 12,
                    color: AgroColors.textSecondary,
                  ),
                ),

              const SizedBox(height: 20),

              // Stats grid
              Row(
                children: [
                  _StatBox(
                      label: 'Members',
                      value: totalMembers,
                      color: AgroColors.primary,),
                  const SizedBox(width: 10),
                  _StatBox(
                      label: 'Total Payments',
                      value: 'ZMW $totalPayments',
                      color: AgroColors.success,),
                ],
              ),

              const SizedBox(height: 20),

              // Payment table
              if (displayPayments.isNotEmpty) ...[
                Table(
                  columnWidths: const {
                    0: FlexColumnWidth(2.5),
                    1: FlexColumnWidth(1.5),
                    2: FlexColumnWidth(1.2),
                    3: FlexColumnWidth(1.5),
                  },
                  children: [
                    TableRow(
                      children: ['Name', 'ZMW', 'Method', 'Status']
                          .map((h) => Padding(
                                padding: const EdgeInsets.only(bottom: 8),
                                child: Text(
                                  h,
                                  style: const TextStyle(
                                    fontSize: 10,
                                    fontWeight: FontWeight.w700,
                                    color: AgroColors.textSecondary,
                                  ),
                                ),
                              ),)
                          .toList(),
                    ),
                    ...displayPayments.map((p) => _tableRow(
                          p['name']?.toString() ?? '',
                          _formatNumber(p['amountZmw']),
                          p['method']?.toString() ?? '',
                          p['status']?.toString() ?? '',
                        ),),
                  ],
                ),

                if (!_showAll && payments.length > 5) ...[
                  const SizedBox(height: 8),
                  GestureDetector(
                    onTap: () => setState(() => _showAll = true),
                    child: Text(
                      '... View all ${payments.length}',
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w600,
                        color: AgroColors.primary,
                      ),
                    ),
                  ),
                ],
              ] else
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 20),
                  child: Text(
                    'No payment records yet.',
                    style: TextStyle(color: AgroColors.textSecondary),
                  ),
                ),

              const SizedBox(height: 28),

              // Signature lines
              const _SignatureLine(label: 'Cooperative Leader Signature'),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildError() => Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.error_outline,
                size: 48, color: AgroColors.textSecondary,),
            const SizedBox(height: 16),
            Text(
              _error!,
              textAlign: TextAlign.center,
              style: const TextStyle(color: AgroColors.textSecondary),
            ),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: _loadData,
              icon: const Icon(Icons.refresh),
              label: const Text('Retry'),
            ),
          ],
        ),
      ),
    );

  Widget _buildEmpty() => const Center(
      child: Padding(
        padding: EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.receipt_long_outlined,
                size: 48, color: AgroColors.textSecondary,),
            SizedBox(height: 16),
            Text(
              'No payment report available',
              style: TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w600,
                color: AgroColors.textSecondary,
              ),
            ),
          ],
        ),
      ),
    );

  String _formatNumber(dynamic value) {
    if (value == null) return '0';
    final n = value is num ? value : num.tryParse(value.toString()) ?? 0;
    if (n == n.toInt()) {
      return n.toInt().toString().replaceAllMapped(
            RegExp(r'(\d{1,3})(?=(\d{3})+(?!\d))'),
            (m) => '${m[1]},',
          );
    }
    return n.toStringAsFixed(2).replaceAllMapped(
          RegExp(r'(\d{1,3})(?=(\d{3})+(?!\d))'),
          (m) => '${m[1]},',
        );
  }

  TableRow _tableRow(
      String name, String zmw, String method, String status,) {
    final statusColor =
        status.toLowerCase() == 'paid' ? AgroColors.success : AgroColors.pending;
    return TableRow(
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Text(name, style: const TextStyle(fontSize: 10)),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Text(zmw,
              style:
                  const TextStyle(fontSize: 10, fontWeight: FontWeight.w600),),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Text(method, style: const TextStyle(fontSize: 10)),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Text(
            status,
            style: TextStyle(
                fontSize: 10,
                color: statusColor,
                fontWeight: FontWeight.w600,),
          ),
        ),
      ],
    );
  }
}

class _StatBox extends StatelessWidget {
  const _StatBox(
      {required this.label, required this.value, required this.color,});

  final String label;
  final String value;
  final Color color;

  @override
  Widget build(BuildContext context) => Expanded(
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: color.withValues(alpha: 0.06),
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: color.withValues(alpha: 0.15)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              label,
              style: TextStyle(fontSize: 11, color: color),
            ),
            const SizedBox(height: 4),
            Text(
              value,
              style: const TextStyle(
                fontSize: 18,
                fontWeight: FontWeight.w800,
                color: AgroColors.textPrimary,
              ),
            ),
          ],
        ),
      ),
    );
}

class _SignatureLine extends StatelessWidget {
  const _SignatureLine({required this.label});

  final String label;

  @override
  Widget build(BuildContext context) => Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          label,
          style: const TextStyle(
            fontSize: 12,
            color: AgroColors.textSecondary,
          ),
        ),
        const SizedBox(height: 8),
        Container(
          height: 1,
          color: AgroColors.divider,
        ),
      ],
    );
}
