import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../../core/farmer_app_controller.dart';
import '../../../core/theme.dart';

class FarmerScoreScreen extends StatefulWidget {
  const FarmerScoreScreen({super.key});

  @override
  State<FarmerScoreScreen> createState() => _FarmerScoreScreenState();
}

class _FarmerScoreScreenState extends State<FarmerScoreScreen> {
  bool _loading = true;
  Map<String, dynamic>? _score;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final controller = context.read<FarmerAppController>();
      final score = await controller.fetchCreditScore();
      if (!mounted) return;
      setState(() {
        _score = score;
        _loading = false;
      });
    } on Exception {
      if (!mounted) return;
      setState(() => _loading = false);
    }
  }

  int get _scoreValue {
    final v = double.tryParse(
        (_score?['score'] ?? _score?['value'] ?? '0').toString(),);
    return v?.toInt() ?? 0;
  }

  String get _band =>
      (_score?['band'] ?? _score?['score_band'] ?? '—').toString();

  List<_Category> get _categories {
    final breakdown = _score?['breakdown'] as Map<String, dynamic>? ?? {};
    return [
      _Category(
        'Repayment History',
        _val(breakdown, 'repayment_history', 'repaymentHistory'),
        Icons.history_rounded,
      ),
      _Category(
        'Land Utilisation',
        _val(breakdown, 'land_utilisation', 'landUtilisation'),
        Icons.landscape_rounded,
      ),
      _Category(
        'Cooperative Membership',
        _val(breakdown, 'cooperative_membership', 'cooperativeMembership'),
        Icons.groups_rounded,
      ),
      _Category(
        'Years Farming',
        _val(breakdown, 'years_farming', 'yearsFarming'),
        Icons.calendar_today_rounded,
      ),
    ].where((c) => c.value > 0 || breakdown.isNotEmpty).toList();
  }

  int _val(Map<String, dynamic> m, String snake, String camel) {
    final v = m[snake] ?? m[camel] ?? 0;
    return (double.tryParse(v.toString()) ?? 0).toInt();
  }

  Color _scoreColor(int value) {
    if (value >= 700) return AgroColors.successBright;
    if (value >= 500) return AgroColors.amber;
    return AgroColors.error;
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: AgroColors.background,
        appBar: agroAppBar(context, 'FarmerScore'),
        body: _loading
            ? const Center(child: CircularProgressIndicator())
            : RefreshIndicator(
                onRefresh: _load,
                child: ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    _buildScoreGauge(),
                    const SizedBox(height: 16),
                    if (_band.isNotEmpty) _buildBandCard(),
                    if (_score?['last_updated'] != null) ...[
                      const SizedBox(height: 8),
                      Center(
                        child: Text(
                          'Last updated: ${_score!['last_updated']}',
                          style: const TextStyle(
                              fontSize: 12, color: AgroColors.textSecondary,),
                        ),
                      ),
                    ],
                    const SizedBox(height: 20),
                    if (_categories.isNotEmpty) ...[
                      const SectionHeader(title: 'Score Breakdown'),
                      ..._categories.map(_buildCategoryBar),
                    ],
                    if (_categories.isEmpty && _scoreValue > 0)
                      const Padding(
                        padding: EdgeInsets.all(24),
                        child: Text(
                          'Detailed breakdown not available yet.',
                          textAlign: TextAlign.center,
                          style: TextStyle(color: AgroColors.textSecondary),
                        ),
                      ),
                    if (_scoreValue == 0)
                      const Padding(
                        padding: EdgeInsets.all(32),
                        child: Text(
                          'No FarmerScore data available yet.\n'
                          'Your score builds as you use Ulimi Connect.',
                          textAlign: TextAlign.center,
                          style: TextStyle(color: AgroColors.textSecondary),
                        ),
                      ),
                  ],
                ),
              ),
      );

  Widget _buildScoreGauge() {
    final color = _scoreColor(_scoreValue);
    final fraction = (_scoreValue / 1000).clamp(0.0, 1.0);

    return Container(
      padding: const EdgeInsets.all(24),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: AgroColors.cardBorder),
      ),
      child: Column(
        children: [
          SizedBox(
            width: 180,
            height: 180,
            child: Stack(
              alignment: Alignment.center,
              children: [
                SizedBox(
                  width: 180,
                  height: 180,
                  child: CircularProgressIndicator(
                    value: fraction,
                    strokeWidth: 14,
                    backgroundColor: AgroColors.cardBorder,
                    valueColor: AlwaysStoppedAnimation<Color>(color),
                    strokeCap: StrokeCap.round,
                  ),
                ),
                Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      '$_scoreValue',
                      style: TextStyle(
                        fontSize: 42,
                        fontWeight: FontWeight.w800,
                        color: color,
                        height: 1,
                      ),
                    ),
                    const SizedBox(height: 4),
                    const Text(
                      'out of 1000',
                      style: TextStyle(
                          fontSize: 13, color: AgroColors.textSecondary,),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildBandCard() => Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: _scoreColor(_scoreValue).withValues(alpha: 0.08),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
              color: _scoreColor(_scoreValue).withValues(alpha: 0.2),),
        ),
        child: Row(
          children: [
            Icon(Icons.stars_rounded,
                color: _scoreColor(_scoreValue), size: 28,),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('Your Band',
                      style: TextStyle(
                          color: AgroColors.textSecondary, fontSize: 12,),),
                  Text(_band,
                      style: TextStyle(
                          color: _scoreColor(_scoreValue),
                          fontSize: 20,
                          fontWeight: FontWeight.w800,),),
                ],
              ),
            ),
            const Icon(Icons.chevron_right_rounded,
                color: AgroColors.textSecondary, size: 20,),
          ],
        ),
      );

  Widget _buildCategoryBar(_Category cat) {
    final fraction = (cat.value / 100).clamp(0.0, 1.0);
    final color = _scoreColor(cat.value);

    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: AgroColors.cardBorder),
        ),
        child: Row(
          children: [
            Container(
              width: 40,
              height: 40,
              decoration: BoxDecoration(
                color: AgroColors.primaryLight,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Icon(cat.icon, color: AgroColors.primary, size: 20),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(cat.name,
                            style: const TextStyle(
                                fontSize: 14,
                                fontWeight: FontWeight.w600,
                                color: AgroColors.textPrimary,),),
                      ),
                      Text('${cat.value}%',
                          style: TextStyle(
                              fontSize: 14,
                              fontWeight: FontWeight.w800,
                              color: color,),),
                    ],
                  ),
                  const SizedBox(height: 6),
                  ClipRRect(
                    borderRadius: BorderRadius.circular(4),
                    child: LinearProgressIndicator(
                      value: fraction,
                      minHeight: 6,
                      backgroundColor: AgroColors.cardBorder,
                      valueColor: AlwaysStoppedAnimation<Color>(color),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Category {
  const _Category(this.name, this.value, this.icon);
  final String name;
  final int value;
  final IconData icon;
}
