import 'dart:io';

import 'package:flutter/material.dart';
import 'package:geolocator/geolocator.dart';
import 'package:provider/provider.dart';

import '../../../core/farmer_app_controller.dart';
import '../../../core/theme.dart';
import '../../../core/tts_service.dart';
import '../services/cropguard_service.dart';
import '../services/tflite_service.dart';

/// CropGuard scan result screen — redesigned.
///
/// Shows disease name, confidence %, severity badge, bilingual advisory,
/// "Hear advice" button, MoA helpline, CEO share toggle, Save & Upload / Discard.
class CropGuardResultScreen extends StatefulWidget {

  const CropGuardResultScreen({
    super.key,
    required this.result,
    required this.imageFile,
  });
  final DetectionResult result;
  final File imageFile;

  @override
  State<CropGuardResultScreen> createState() => _CropGuardResultScreenState();
}

class _CropGuardResultScreenState extends State<CropGuardResultScreen> {
  bool _shareWithCEO = true;
  bool _isSubmitting = false;

  Color get _severityColor => switch (widget.result.severity.toUpperCase()) {
        'CRITICAL' => AgroColors.severityCritical,
        'HIGH' => AgroColors.severityHigh,
        'MEDIUM' => AgroColors.severityMedium,
        _ => AgroColors.severityLow,
      };

  Future<void> _submitDetection() async {
    if (widget.result.isUncertain) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Low-confidence scans are not uploaded. Please retake the photo.'),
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
        farmerId: ctrl.farmerUuid ?? ctrl.farmerId ?? '',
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
      Navigator.pop(context);
    } on Exception catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Upload failed: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _isSubmitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final result = widget.result;

    return Scaffold(
      backgroundColor: Colors.black,
      body: Column(
        children: [
          // ── Image preview ──
          Expanded(
            flex: 4,
            child: Stack(
              fit: StackFit.expand,
              children: [
                Image.file(widget.imageFile, fit: BoxFit.cover),
                // Gradient overlay at bottom
                Positioned(
                  bottom: 0,
                  left: 0,
                  right: 0,
                  child: Container(
                    height: 60,
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        begin: Alignment.topCenter,
                        end: Alignment.bottomCenter,
                        colors: [Colors.transparent, Colors.black.withValues(alpha: 0.6)],
                      ),
                    ),
                  ),
                ),
                // Back button
                Positioned(
                  top: MediaQuery.of(context).padding.top + 8,
                  left: 8,
                  child: IconButton(
                    icon: const Icon(Icons.arrow_back, color: Colors.white),
                    onPressed: () => Navigator.pop(context),
                  ),
                ),
              ],
            ),
          ),

          // ── Result panel ──
          Expanded(
            flex: 6,
            child: Container(
              width: double.infinity,
              decoration: const BoxDecoration(
                color: AgroColors.background,
                borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
              ),
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 32),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    // ── Disease card ──
                    Container(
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
                              color: AgroColors.background,
                              borderRadius: BorderRadius.circular(10),
                            ),
                            child: const Icon(Icons.image_outlined,
                                color: AgroColors.textSecondary, size: 24,),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  result.isUncertain ? 'Unable to identify' : result.diseaseName,
                                  style: const TextStyle(
                                    fontSize: 17,
                                    fontWeight: FontWeight.w800,
                                    color: AgroColors.textPrimary,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  '${(result.confidence * 100).toStringAsFixed(0)}% confident',
                                  style: const TextStyle(
                                    fontSize: 13,
                                    color: AgroColors.textSecondary,
                                  ),
                                ),
                                const SizedBox(height: 6),
                                StatusPill(label: result.severity, color: _severityColor),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),

                    // Severity progress bar
                    const SizedBox(height: 4),
                    ClipRRect(
                      borderRadius: BorderRadius.circular(4),
                      child: LinearProgressIndicator(
                        value: result.confidence,
                        backgroundColor: AgroColors.divider,
                        color: _severityColor,
                        minHeight: 4,
                      ),
                    ),

                    const SizedBox(height: 20),

                    // ── Advisory card ──
                    Container(
                      padding: const EdgeInsets.all(16),
                      decoration: BoxDecoration(
                        color: AgroColors.goldenLight,
                        borderRadius: BorderRadius.circular(16),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              const Text(
                                'Advisory',
                                style: TextStyle(
                                  fontSize: 15,
                                  fontWeight: FontWeight.w700,
                                  color: AgroColors.textPrimary,
                                ),
                              ),
                              const Spacer(),
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                                decoration: BoxDecoration(
                                  color: Colors.white,
                                  borderRadius: BorderRadius.circular(12),
                                  border: Border.all(color: AgroColors.cardBorder),
                                ),
                                child: const Text(
                                  'Bemba ✓',
                                  style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          // Local language advisory
                          Text(
                            result.advisory.isNotEmpty
                                ? result.advisory
                                : 'Report this issue to your camp extension officer for assistance.',
                            style: TextStyle(
                              fontSize: 14,
                              fontStyle: FontStyle.italic,
                              color: AgroColors.textPrimary.withValues(alpha: 0.8),
                              height: 1.5,
                            ),
                          ),
                          const SizedBox(height: 8),
                          // English advisory
                          Text(
                            result.advisory.isNotEmpty
                                ? result.advisory
                                : 'Report this to your camp extension officer for follow-up.',
                            style: const TextStyle(
                              fontSize: 13,
                              color: AgroColors.textSecondary,
                              height: 1.4,
                            ),
                          ),
                          const SizedBox(height: 14),
                          HearThisButton(
                            label: 'Hear advice in Bemba',
                            onTap: () => speakCropGuardAdvisory(
                              diseaseName: result.label,
                              confidence: result.confidence.toStringAsFixed(1),
                              severity: result.severity,
                              advisory: result.advisory.isNotEmpty
                                  ? result.advisory
                                  : 'Report this to your camp extension officer for follow-up.',
                            ),
                          ),
                          const SizedBox(height: 12),
                          const Row(
                            children: [
                              Icon(Icons.phone, size: 16, color: AgroColors.primary),
                              SizedBox(width: 6),
                              Text(
                                'MoA Helpline: 0800-001-001 (free)',
                                style: TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.w600,
                                  color: AgroColors.textPrimary,
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),

                    const SizedBox(height: 16),

                    // ── Share with CEO toggle ──
                    Container(
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(color: AgroColors.cardBorder),
                      ),
                      child: Row(
                        children: [
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                const Text(
                                  'Share scan with my Camp Extension\nOfficer for follow-up?',
                                  style: TextStyle(
                                    fontSize: 14,
                                    fontWeight: FontWeight.w600,
                                    color: AgroColors.textPrimary,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Builder(
                                  builder: (context) {
                                    final profile = context.read<FarmerAppController>().profile;
                                    final camp = profile?['camp']?.toString() ?? '';
                                    final subtitle = camp.isNotEmpty
                                        ? 'This will share your scan with\n$camp'
                                        : 'This will share your scan with your camp officer';
                                    return Text(
                                      subtitle,
                                      style: const TextStyle(
                                        fontSize: 12,
                                        color: AgroColors.textSecondary,
                                      ),
                                    );
                                  },
                                ),
                              ],
                            ),
                          ),
                          Switch(
                            value: _shareWithCEO,
                            onChanged: (v) => setState(() => _shareWithCEO = v),
                            activeThumbColor: AgroColors.primary,
                          ),
                        ],
                      ),
                    ),

                    const SizedBox(height: 24),

                    // ── Actions ──
                    SizedBox(
                      width: double.infinity,
                      child: FilledButton(
                        onPressed: _isSubmitting ? null : _submitDetection,
                        child: _isSubmitting
                            ? const SizedBox(
                                width: 20,
                                height: 20,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                  color: Colors.white,
                                ),
                              )
                            : const Text('Save & Upload'),
                      ),
                    ),
                    const SizedBox(height: 10),
                    Center(
                      child: TextButton(
                        onPressed: () => Navigator.pop(context),
                        child: const Text(
                          'Discard Scan',
                          style: TextStyle(
                            color: AgroColors.textSecondary,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
