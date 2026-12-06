/// CropGuard detection result screen — shows scan outcome to the farmer.
///
/// Displays:
/// - Disease name with severity badge (colour-coded)
/// - Confidence percentage
/// - Advisory text (in chosen language)
/// - MoA emergency contact number
/// - Upload consent toggle
/// - "Save & Upload" button → sends to backend API
library;
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:geolocator/geolocator.dart';
import 'package:provider/provider.dart';

import '../../../core/farmer_app_controller.dart';
import '../services/cropguard_service.dart';
import '../services/tflite_service.dart';
import '../widgets/advisory_card.dart';
import '../widgets/severity_badge.dart';

class DetectionResultScreen extends StatefulWidget {

  const DetectionResultScreen({
    super.key,
    required this.result,
    required this.imageFile,
  });
  final DetectionResult result;
  final File imageFile;

  @override
  State<DetectionResultScreen> createState() => _DetectionResultScreenState();
}

class _DetectionResultScreenState extends State<DetectionResultScreen> {
  bool _consentedUpload = false;
  bool _isSubmitting = false;

  Future<void> _submitDetection() async {
    if (widget.result.isUncertain) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Low-confidence scans are not uploaded. Please retake the photo or contact your Camp Extension Officer.',
          ),
        ),
      );
      return;
    }

    setState(() => _isSubmitting = true);

    try {
      double? latitude;
      double? longitude;
      try {
        var permission = await Geolocator.checkPermission();
        if (permission == LocationPermission.denied) {
          permission = await Geolocator.requestPermission();
        }
        if (permission == LocationPermission.always ||
            permission == LocationPermission.whileInUse) {
          final position = await Geolocator.getCurrentPosition(
            desiredAccuracy: LocationAccuracy.medium,
          ).timeout(const Duration(seconds: 5));
          latitude = position.latitude;
          longitude = position.longitude;
        }
      } on Exception catch (e) {
        debugPrint('[CropGuard] Geolocation failed: $e');
      }

      if (!mounted) return;
      final ctrl = context.read<FarmerAppController>();
      final service = CropGuardService(
        baseUrl: ctrl.api.baseUrl,
        getAuthToken: () => ctrl.accessToken ?? '',
      );
      await service.submitDetection(
        farmerId: ctrl.farmerId ?? '',
        diseaseLabel: widget.result.label,
        severity: widget.result.severity,
        confidence: widget.result.confidence,
        imageFile: widget.imageFile,
        gpsLat: latitude,
        gpsLng: longitude,
      );

      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Detection saved successfully!'),
          backgroundColor: Colors.green,
        ),
      );
      Navigator.pop(context); // Return to camera or history
    } on Exception catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('Upload failed: $e')));
      }
    } finally {
      if (mounted) setState(() => _isSubmitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final result = widget.result;
    final isHealthy = result.severity.toUpperCase() == 'LOW' &&
        result.diseaseName.toLowerCase().contains('healthy');

    return Scaffold(
      appBar: AppBar(
        title: const Text('Scan Result'),
        backgroundColor: Colors.green.shade800,
      ),
      body: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(
              height: MediaQuery.of(context).size.height * 0.36,
              child: Image.file(
                widget.imageFile,
                fit: BoxFit.cover,
                errorBuilder: (_, __, ___) => const ColoredBox(
                  color: Colors.black12,
                  child: Center(child: Icon(Icons.broken_image, size: 48)),
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
            // Disease name + severity badge
            Card(
              elevation: 4,
              child: Padding(
                padding: const EdgeInsets.all(20),
                child: Column(
                  children: [
                    Icon(
                      isHealthy ? Icons.check_circle : Icons.warning_amber,
                      size: 64,
                      color: isHealthy ? Colors.green : Colors.orange.shade800,
                    ),
                    const SizedBox(height: 12),
                    Text(
                      result.isUncertain ? 'Unable to identify disease' : result.diseaseName,
                      style: Theme.of(context).textTheme.headlineSmall,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 8),
                    if (!result.isUncertain) SeverityBadge(severity: result.severity),
                    const SizedBox(height: 12),
                    Text(
                      '${(result.confidence * 100).toStringAsFixed(1)}% confidence',
                      style: Theme.of(context).textTheme.bodyLarge?.copyWith(
                        color: Colors.grey.shade600,
                      ),
                    ),
                    if (result.isUncertain) ...[
                      const SizedBox(height: 8),
                      const Chip(
                        label: Text('Low confidence — request CEO visit'),
                        backgroundColor: Color(0xFFFFF3E0),
                        avatar: Icon(Icons.info_outline, size: 18),
                      ),
                    ],
                  ],
                ),
              ),
            ),

            const SizedBox(height: 16),

            // Advisory card
            AdvisoryCard(advisory: result.advisory),

            const SizedBox(height: 16),

            // Upload consent
            if (!isHealthy) ...[
              SwitchListTile(
                title: const Text('Share image for model improvement'),
                subtitle: const Text(
                  "Your photo will help improve CropGuard's accuracy "
                  'for all Zambian farmers.',
                ),
                value: _consentedUpload,
                onChanged: (v) => setState(() => _consentedUpload = v),
                activeThumbColor: Colors.green,
              ),
              const SizedBox(height: 16),
            ],

            // Submit button
            ElevatedButton.icon(
              onPressed: _isSubmitting ? null : _submitDetection,
              icon: _isSubmitting
                  ? const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.cloud_upload),
              label: Text(_isSubmitting ? 'Saving...' : 'Save & Upload'),
              style: ElevatedButton.styleFrom(
                backgroundColor: Colors.green.shade700,
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(vertical: 16),
                textStyle: const TextStyle(fontSize: 16),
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
