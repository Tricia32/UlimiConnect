/// CropGuard detection history screen — lists all past scans for the farmer.
///
/// Fetches from `GET /api/v1/cropguard/detections/my/` and displays a
/// chronologically ordered list with severity badges and tap-to-expand
/// details.
library;
import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../../core/farmer_app_controller.dart';
import '../models/detection.dart';
import '../services/cropguard_service.dart';
import '../widgets/severity_badge.dart';

class DetectionHistoryScreen extends StatefulWidget {
  const DetectionHistoryScreen({super.key});

  @override
  State<DetectionHistoryScreen> createState() => _DetectionHistoryScreenState();
}

class _DetectionHistoryScreenState extends State<DetectionHistoryScreen> {
  List<Detection>? _detections;
  bool _isLoading = true;
  String? _error;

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
      final cropGuardService = CropGuardService(
        baseUrl: ctrl.api.baseUrl,
        getAuthToken: () => ctrl.accessToken ?? '',
      );
      final detections = await cropGuardService.getMyDetections();
      setState(() {
        _detections = detections;
        _isLoading = false;
      });
    } on Exception catch (e) {
      setState(() {
        _error = e.toString();
        _isLoading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
      appBar: AppBar(
        title: const Text('My Scan History'),
        backgroundColor: Colors.green.shade800,
      ),
      body: _buildBody(),
    );

  Widget _buildBody() {
    if (_isLoading) {
      return const Center(child: CircularProgressIndicator());
    }

    if (_error != null) {
      return Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            const Icon(Icons.error_outline, size: 48, color: Colors.red),
            const SizedBox(height: 16),
            Text('Error: $_error'),
            const SizedBox(height: 16),
            ElevatedButton(
              onPressed: _loadDetections,
              child: const Text('Retry'),
            ),
          ],
        ),
      );
    }

    if (_detections == null || _detections!.isEmpty) {
      return const Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.search_off, size: 64, color: Colors.grey),
            SizedBox(height: 16),
            Text(
              'No scans yet',
              style: TextStyle(fontSize: 18, color: Colors.grey),
            ),
            SizedBox(height: 8),
            Text(
              'Use the camera to scan your crops for diseases',
              style: TextStyle(color: Colors.grey),
            ),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: _loadDetections,
      child: ListView.builder(
        padding: const EdgeInsets.all(8),
        itemCount: _detections!.length,
        itemBuilder: (context, index) {
          final detection = _detections![index];
          return _DetectionCard(detection: detection);
        },
      ),
    );
  }
}

class _DetectionCard extends StatelessWidget {

  const _DetectionCard({required this.detection});
  final Detection detection;

  @override
  Widget build(BuildContext context) => Card(
      margin: const EdgeInsets.symmetric(vertical: 4, horizontal: 8),
      child: ListTile(
        leading: Icon(
          detection.isCritical ? Icons.warning : Icons.eco,
          color: detection.isCritical ? Colors.red : Colors.green,
          size: 36,
        ),
        title: Text(detection.pestOrDisease),
        subtitle: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (detection.crop.isNotEmpty || detection.camp.isNotEmpty)
              Text(
                [detection.crop, detection.camp]
                    .where((value) => value.trim().isNotEmpty)
                    .join(' — '),
              ),
            const SizedBox(height: 4),
            Row(
              children: [
                SeverityBadge(severity: detection.severity),
                const SizedBox(width: 8),
                Text(
                  '${(detection.confidence * 100).toStringAsFixed(0)}%',
                  style: const TextStyle(fontWeight: FontWeight.bold),
                ),
              ],
            ),
            const SizedBox(height: 2),
            Text(
              _formatDate(detection.detectedAt),
              style: TextStyle(color: Colors.grey.shade500, fontSize: 12),
            ),
          ],
        ),
        isThreeLine: true,
        trailing: detection.submissionSource.toLowerCase() == 'farmer'
          || detection.submissionSource == 'FARMER_APP'
            ? const Chip(label: Text('Self', style: TextStyle(fontSize: 10)))
            : const Chip(label: Text('CEO', style: TextStyle(fontSize: 10))),
      ),
    );

  String _formatDate(DateTime date) => '${date.day}/${date.month}/${date.year} '
        '${date.hour.toString().padLeft(2, '0')}:${date.minute.toString().padLeft(2, '0')}';
}
