import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../../core/farmer_app_controller.dart';
import '../../../core/theme.dart';
import '../models/detection.dart';
import '../services/cropguard_service.dart';
import 'camera_screen.dart';

/// My CropGuard History screen — redesigned.
///
/// Shows scan count, follow-up count, list with date/time, disease name,
/// severity badge, CEO follow-up status, and "Scan New Crop" FAB.
class CropGuardHistoryScreen extends StatefulWidget {
  const CropGuardHistoryScreen({super.key});

  @override
  State<CropGuardHistoryScreen> createState() => _CropGuardHistoryScreenState();
}

class _CropGuardHistoryScreenState extends State<CropGuardHistoryScreen> {
  bool _isLoading = true;
  String? _error;
  List<Detection> _detections = [];

  @override
  void initState() {
    super.initState();
    _loadDetections();
  }

  Future<void> _loadDetections() async {
    setState(() {
      _isLoading = true;
      _error = null;
    });

    try {
      final ctrl = context.read<FarmerAppController>();
      final service = CropGuardService(
        baseUrl: ctrl.api.baseUrl,
        getAuthToken: () => ctrl.accessToken ?? '',
      );
      final detections = await service.getMyDetections();
      if (!mounted) return;
      setState(() {
        _detections = detections;
        _isLoading = false;
      });
    } on Exception catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Could not load scan history';
        _isLoading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final detections = _detections
        .map(_ScanHistoryItem.fromDetection)
        .toList(growable: false);
    final ceoFollowUps = detections.where((s) => s.followUpDone).length;

    return Scaffold(
      appBar: agroAppBar(context, 'My CropGuard History'),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Summary
          if (!_isLoading && _error == null)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
              child: Text(
                '${detections.length} past scans · $ceoFollowUps follow-ups by CEO',
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 13,
                  color: AgroColors.textSecondary,
                ),
              ),
            ),

          // Scan list
          Expanded(
            child: _isLoading
                ? const Center(child: CircularProgressIndicator())
                : _error != null
                    ? Center(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text(
                              _error!,
                              style: const TextStyle(
                                color: AgroColors.textSecondary,
                              ),
                            ),
                            const SizedBox(height: 12),
                            FilledButton(
                              onPressed: _loadDetections,
                              child: const Text('Retry'),
                            ),
                          ],
                        ),
                      )
                    : RefreshIndicator(
                        onRefresh: _loadDetections,
                        child: detections.isEmpty
                            ? ListView(
                                padding: const EdgeInsets.fromLTRB(16, 40, 16, 100),
                                children: const [
                                  Center(
                                    child: Text(
                                      'No scans yet',
                                      style: TextStyle(
                                        color: AgroColors.textSecondary,
                                      ),
                                    ),
                                  ),
                                ],
                              )
                            : ListView.separated(
                                padding: const EdgeInsets.fromLTRB(16, 4, 16, 100),
                                itemCount: detections.length,
                                separatorBuilder: (_, __) => const Divider(height: 1),
                                itemBuilder: (_, i) => _ScanHistoryTile(item: detections[i]),
                              ),
                      ),
          ),
        ],
      ),
      floatingActionButton: Padding(
        padding: const EdgeInsets.only(bottom: 80),
        child: FloatingActionButton.extended(
          onPressed: () {
            Navigator.of(context).push(
              MaterialPageRoute(builder: (_) => const CameraScreen()),
            );
          },
          backgroundColor: AgroColors.primary,
          foregroundColor: Colors.white,
          icon: const Icon(Icons.crop_free_rounded),
          label: const Text('Scan New Crop'),
        ),
      ),
      floatingActionButtonLocation: FloatingActionButtonLocation.centerFloat,
    );
  }
}

class _ScanHistoryTile extends StatelessWidget {
  const _ScanHistoryTile({required this.item});

  final _ScanHistoryItem item;

  Color get _severityColor => switch (item.severity.toUpperCase()) {
        'CRITICAL' => AgroColors.severityCritical,
        'HIGH' => AgroColors.severityHigh,
        'MEDIUM' => AgroColors.severityMedium,
        _ => AgroColors.severityLow,
      };

  @override
  Widget build(BuildContext context) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 12),
      child: Row(
        children: [
          // Image placeholder
          Container(
            width: 44,
            height: 44,
            decoration: BoxDecoration(
              color: AgroColors.background,
              borderRadius: BorderRadius.circular(10),
            ),
            child: const Icon(Icons.image_outlined, color: AgroColors.textSecondary, size: 22),
          ),
          const SizedBox(width: 12),

          // Details
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  item.date,
                  style: const TextStyle(
                    fontSize: 11,
                    color: AgroColors.textSecondary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  item.disease,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: AgroColors.textPrimary,
                  ),
                ),
                const SizedBox(height: 4),
                StatusPill(label: item.severity, color: _severityColor),
                const SizedBox(height: 4),
                Text(
                  item.followUp,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12,
                    color: item.followUpDone ? AgroColors.success : AgroColors.textSecondary,
                    fontWeight: item.followUpDone ? FontWeight.w600 : FontWeight.normal,
                  ),
                ),
              ],
            ),
          ),

          const Icon(Icons.chevron_right, color: AgroColors.textSecondary),
        ],
      ),
    );
}

class _ScanHistoryItem {
  const _ScanHistoryItem({
    required this.date,
    required this.disease,
    required this.severity,
    required this.followUp,
    required this.followUpDone,
  });

  factory _ScanHistoryItem.fromDetection(Detection detection) {
    final ts = detection.detectedAt;
    final date =
        '${ts.day.toString().padLeft(2, '0')} ${_month(ts.month)} ${ts.year} · ${ts.hour.toString().padLeft(2, '0')}:${ts.minute.toString().padLeft(2, '0')}';
    final healthy = detection.pestOrDisease.trim().isEmpty ||
        detection.pestOrDisease.toLowerCase().contains('healthy');
    final followUpDone = detection.isCritical || !healthy;
    return _ScanHistoryItem(
      date: date,
      disease: detection.pestOrDisease.isNotEmpty
          ? detection.pestOrDisease
          : 'Healthy Crop',
      severity: detection.severity,
      followUp: healthy
          ? 'No disease detected'
          : (detection.recommendations.isNotEmpty
              ? detection.recommendations
              : 'Follow-up recommended'),
      followUpDone: followUpDone,
    );
  }

  final String date;
  final String disease;
  final String severity;
  final String followUp;
  final bool followUpDone;

  static String _month(int month) {
    const months = [
      'Jan',
      'Feb',
      'Mar',
      'Apr',
      'May',
      'Jun',
      'Jul',
      'Aug',
      'Sep',
      'Oct',
      'Nov',
      'Dec',
    ];
    return months[month - 1];
  }
}
