import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/farmer_app_controller.dart';
import '../../core/l10n/farmer_localization.dart';
import '../../core/theme.dart';

class MarketPricesScreen extends StatefulWidget {
  const MarketPricesScreen({super.key});

  @override
  State<MarketPricesScreen> createState() => _MarketPricesScreenState();
}

class _MarketPricesScreenState extends State<MarketPricesScreen> {
  bool _loading = true;
  List<Map<String, dynamic>> _prices = [];
  String _selectedCrop = 'ALL';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() => _loading = true);
    try {
      final controller = context.read<FarmerAppController>();
      final prices = await controller.fetchMarketPrices();
      if (!mounted) return;
      setState(() {
        _prices = prices;
        if (!_crops.contains(_selectedCrop)) _selectedCrop = 'ALL';
        _loading = false;
      });
    } on Exception {
      if (!mounted) return;
      setState(() => _loading = false);
    }
  }

  List<String> get _crops {
    final crops = <String>{};
    for (final p in _prices) {
      final crop = (p['commodity'] ?? p['crop'] ?? '').toString();
      if (crop.isNotEmpty) crops.add(crop);
    }
    return ['ALL', ...crops.toList()..sort()];
  }

  List<Map<String, dynamic>> get _filtered {
    if (_selectedCrop == 'ALL') return _prices;
    return _prices.where((p) {
      final crop = (p['commodity'] ?? p['crop'] ?? '').toString();
      return crop == _selectedCrop;
    }).toList();
  }

  String _premiumLabel(Map<String, dynamic> p) {
    final floor = double.tryParse(
        (p['floor_price'] ?? p['reference_price'] ?? '0').toString(),);
    final market = double.tryParse(
        (p['open_market_price'] ?? p['market_price'] ?? '0').toString(),);
    if (floor == null || market == null || floor == 0) return '';
    final pct = (market - floor) / floor * 100;
    final sign = pct >= 0 ? '+' : '';
    return '$sign${pct.toStringAsFixed(1)}%';
  }

  Color _premiumColor(Map<String, dynamic> p) {
    final label = _premiumLabel(p);
    if (label.isEmpty) return AgroColors.textSecondary;
    if (label.startsWith('+')) {
      final pct = double.tryParse(
          label.replaceAll('+', '').replaceAll('%', ''),);
      if (pct != null && pct >= 15) return AgroColors.successBright;
      return AgroColors.success;
    }
    return AgroColors.error;
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: AgroColors.background,
        appBar: agroAppBar(context, context.watch<FarmerLocalizationController>().t('market.title')),
        body: _loading
            ? const Center(child: CircularProgressIndicator())
            : RefreshIndicator(
                onRefresh: _load,
                child: ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.all(16),
                  children: [
                    _buildSummaryCards(context.watch<FarmerLocalizationController>()),
                    const SizedBox(height: 16),
                    _buildCropFilter(context.watch<FarmerLocalizationController>()),
                    const SizedBox(height: 12),
                    if (_filtered.isEmpty)
                      Padding(
                        padding: const EdgeInsets.all(32),
                        child: Text(
                          context.watch<FarmerLocalizationController>().t('market.noPrices'),
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: AgroColors.textSecondary),
                        ),
                      )
                    else
                      ..._filtered.map((p) => p['source'] == 'ZAMACE'
                          ? _ExchangeCard(price: p)
                          : _PriceCard(
                            price: p,
                            premiumLabel: _premiumLabel(p),
                            premiumColor: _premiumColor(p),
                          ),),
                  ],
                ),
              ),
      );

  Widget _buildSummaryCards(FarmerLocalizationController localization) {
    final totalCrops = _crops.length - 1; // minus 'ALL'
    var aboveFloor = 0;
    for (final p in _prices) {
      final label = _premiumLabel(p);
      if (label.startsWith('+')) aboveFloor++;
    }

    return Row(
      children: [
        Expanded(
          child: Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: AgroColors.primary,
              borderRadius: BorderRadius.circular(16),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(localization.t('market.cropsTracked'),
                    style: TextStyle(color: Colors.white70, fontSize: 12),),
                const SizedBox(height: 4),
                Text('$totalCrops',
                    style: const TextStyle(
                        color: Colors.white,
                        fontSize: 28,
                        fontWeight: FontWeight.w800,),),
              ],
            ),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: aboveFloor > 0
                  ? AgroColors.successBright.withValues(alpha: 0.15)
                  : AgroColors.primaryLight,
              borderRadius: BorderRadius.circular(16),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(localization.t('market.aboveFloor'),
                    style: TextStyle(
                        color: AgroColors.textSecondary, fontSize: 12,),),
                const SizedBox(height: 4),
                Text('$aboveFloor',
                    style: TextStyle(
                        color: aboveFloor > 0
                            ? AgroColors.successBright
                            : AgroColors.textPrimary,
                        fontSize: 28,
                        fontWeight: FontWeight.w800,),),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildCropFilter(FarmerLocalizationController localization) => SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          children: _crops
              .map((crop) => Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text(
                        crop == 'ALL'
                            ? localization.t('market.allCrops')
                            : '${crop[0].toUpperCase()}${crop.substring(1)}',
                      ),
                      selected: _selectedCrop == crop,
                      onSelected: (_) => setState(() => _selectedCrop = crop),
                      selectedColor: AgroColors.primary,
                      labelStyle: TextStyle(
                        color: _selectedCrop == crop
                            ? Colors.white
                            : AgroColors.textSecondary,
                        fontWeight: FontWeight.w600,
                        fontSize: 12,
                      ),
                      backgroundColor: Colors.white,
                      side: BorderSide(
                        color: _selectedCrop == crop
                            ? AgroColors.primary
                            : AgroColors.cardBorder,
                      ),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(20),
                      ),
                    ),
                  ),)
              .toList(),
        ),
      );
}

class _ExchangeCard extends StatelessWidget {
  const _ExchangeCard({required this.price});

  final Map<String, dynamic> price;

  @override
  Widget build(BuildContext context) {
    final tonne = double.tryParse(price['zmw_per_tonne'].toString());
    final stale = price['stale'] == true;
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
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
            "${price['commodity']} · ${price['region']} · Grade ${price['grade']}",
            style: const TextStyle(
              color: AgroColors.primary,
              fontWeight: FontWeight.w700,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            "ZMW ${price['zmw_per_50kg']} / 50 kg",
            style: const TextStyle(
              fontSize: 20,
              fontWeight: FontWeight.w800,
              color: AgroColors.textPrimary,
            ),
          ),
          const SizedBox(height: 4),
          if (tonne != null)
            Text('ZAMACE spot · ZMW ${tonne.toStringAsFixed(2)} / tonne')
          else
            const Text('ZAMACE spot'),
          Text(
            "${price['observed_on']}${stale ? ' · Over 7 days old' : ''}",
            style: TextStyle(
              color: stale ? AgroColors.error : AgroColors.textSecondary,
              fontSize: 12,
            ),
          ),
        ],
      ),
    );
  }
}

class _PriceCard extends StatelessWidget {
  const _PriceCard({
    required this.price,
    required this.premiumLabel,
    required this.premiumColor,
  });
  final Map<String, dynamic> price;
  final String premiumLabel;
  final Color premiumColor;

  @override
  Widget build(BuildContext context) {
    final crop = (price['commodity'] ?? price['crop'] ?? '').toString();
    final floor = _fmtPrice(price['floor_price'] ?? price['reference_price']);
    final market =
        _fmtPrice(price['open_market_price'] ?? price['market_price']);
    final unit = (price['unit'] ?? 'ZMW/50kg').toString();
    final trend = (price['trend'] ?? '').toString();
    final region = (price['region'] ?? price['district'] ?? '').toString();

    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: AgroColors.cardBorder),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  color: AgroColors.primaryLight,
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  '${crop[0].toUpperCase()}${crop.substring(1)}',
                  style: const TextStyle(
                    color: AgroColors.primary,
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              if (trend.isNotEmpty)
                Icon(
                  trend == 'up'
                      ? Icons.trending_up_rounded
                      : trend == 'down'
                          ? Icons.trending_down_rounded
                          : Icons.trending_flat_rounded,
                  color: trend == 'up'
                      ? AgroColors.successBright
                      : trend == 'down'
                          ? AgroColors.error
                          : AgroColors.textSecondary,
                  size: 18,
                ),
              const Spacer(),
              if (premiumLabel.isNotEmpty)
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                  decoration: BoxDecoration(
                    color: premiumColor.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(12),
                    border:
                        Border.all(color: premiumColor.withValues(alpha: 0.3)),
                  ),
                  child: Text(
                    premiumLabel,
                    style: TextStyle(
                      color: premiumColor,
                      fontSize: 12,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 14),
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('Reference price',
                        style: TextStyle(
                            color: AgroColors.textSecondary, fontSize: 11,),),
                    const SizedBox(height: 2),
                    Text('ZMW $floor',
                        style: const TextStyle(
                            fontSize: 20,
                            fontWeight: FontWeight.w800,
                            color: AgroColors.textPrimary,),),
                  ],
                ),
              ),
              Container(
                width: 1,
                height: 40,
                color: AgroColors.cardBorder,
              ),
              const SizedBox(width: 16),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('Open Market',
                        style: TextStyle(
                            color: AgroColors.textSecondary, fontSize: 11,),),
                    const SizedBox(height: 2),
                    Text('ZMW $market',
                        style: const TextStyle(
                            fontSize: 20,
                            fontWeight: FontWeight.w800,
                            color: AgroColors.textPrimary,),),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              if (region.isNotEmpty)
                Text(region,
                    style: const TextStyle(
                        fontSize: 11, color: AgroColors.textSecondary,),),
              const Spacer(),
              Text(unit,
                  style: const TextStyle(
                      fontSize: 11, color: AgroColors.textSecondary,),),
            ],
          ),
        ],
      ),
    );
  }

  String _fmtPrice(dynamic v) {
    final n = double.tryParse(v?.toString() ?? '');
    if (n == null) return '—';
    return n.toStringAsFixed(n == n.roundToDouble() ? 0 : 2);
  }
}
