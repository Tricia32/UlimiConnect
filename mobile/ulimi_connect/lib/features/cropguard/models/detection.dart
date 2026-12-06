/// CropGuard detection data model — mirrors backend `CropGuardDetection`.
class Detection {

  Detection({
    required this.id,
    required this.farmerId,
    this.submittedByName,
    required this.submissionSource,
    required this.camp,
    required this.province,
    required this.district,
    required this.crop,
    required this.pestOrDisease,
    required this.severity,
    required this.confidence,
    this.imageUrl,
    this.latitude,
    this.longitude,
    this.consentedUpload = false,
    this.recommendations = '',
    required this.detectedAt,
  });

  factory Detection.fromJson(Map<String, dynamic> json) {
    final diseaseLabel =
      json['pest_or_disease'] as String? ?? json['disease_label'] as String? ?? '';
    final gpsLocation = json['gps_location'];

    return Detection(
      id: json['id'] as String,
      farmerId:
        json['farmer'] as String? ?? json['farmer_id'] as String? ?? '',
      submittedByName: json['submitted_by_name'] as String?,
      submissionSource: json['submission_source'] as String? ??
        json['submitted_by_role'] as String? ??
        'FARMER_APP',
      camp: json['camp'] as String? ?? '',
      province: json['province'] as String? ?? '',
      district: json['district'] as String? ?? '',
      crop: json['crop'] as String? ?? _extractCrop(diseaseLabel),
      pestOrDisease: diseaseLabel,
      severity: json['severity'] as String,
      confidence: (json['confidence'] as num).toDouble(),
      imageUrl: json['image_url'] as String?,
      latitude: json['latitude'] != null
        ? (json['latitude'] as num).toDouble()
        : gpsLocation is Map<String, dynamic> && gpsLocation['lat'] != null
          ? (gpsLocation['lat'] as num).toDouble()
          : null,
      longitude: json['longitude'] != null
        ? (json['longitude'] as num).toDouble()
        : gpsLocation is Map<String, dynamic> && gpsLocation['lng'] != null
          ? (gpsLocation['lng'] as num).toDouble()
          : null,
      consentedUpload: json['consented_upload'] as bool? ?? false,
      recommendations:
        json['recommendations'] as String? ?? json['advisory_text'] as String? ?? '',
      detectedAt: DateTime.parse(
      (json['detected_at'] ?? json['created_at']) as String,
      ),
    );
  }
  final String id;
  final String farmerId;
  final String? submittedByName;
  final String submissionSource;
  final String camp;
  final String province;
  final String district;
  final String crop;
  final String pestOrDisease;
  final String severity;
  final double confidence;
  final String? imageUrl;
  final double? latitude;
  final double? longitude;
  final bool consentedUpload;
  final String recommendations;
  final DateTime detectedAt;

  Map<String, dynamic> toJson() => {
      'crop': crop,
      'pest_or_disease': pestOrDisease,
      'severity': severity,
      'confidence': confidence,
      if (imageUrl != null) 'image_url': imageUrl,
      if (latitude != null) 'latitude': latitude,
      if (longitude != null) 'longitude': longitude,
      'consented_upload': consentedUpload,
      'recommendations': recommendations,
    };

  /// Severity colour mapping for UI badges.
  bool get isCritical => severity == 'HIGH' || severity == 'CRITICAL';

  static String _extractCrop(String diseaseLabel) {
    final match = RegExp(r'\((.+?)\)').firstMatch(diseaseLabel);
    return match?.group(1) ?? '';
  }
}
