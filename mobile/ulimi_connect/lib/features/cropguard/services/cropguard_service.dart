/// CropGuard API client — communicates with `cropguard/detections/`.
///
/// Used by the Farmer app for self-scan submissions and history retrieval.
library;
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import '../models/detection.dart';

class CropGuardService {

  CropGuardService({required this.baseUrl, required this.getAuthToken});
  final String baseUrl;
  final String Function() getAuthToken;

  Map<String, String> get _headers => {
    'Content-Type': 'application/json',
    if (getAuthToken().trim().isNotEmpty)
      'Authorization': 'Bearer ${getAuthToken().trim()}',
  };

  Future<_UploadUrlResponse> _requestUploadUrl() async {
    _requireAuthToken();

    final response = await http.post(
      Uri.parse('$baseUrl/cropguard/detections/upload-url/'),
      headers: _headers,
      body: jsonEncode(const <String, dynamic>{}),
    );

    if (response.statusCode == 200) {
      return _UploadUrlResponse.fromJson(
        jsonDecode(response.body) as Map<String, dynamic>,
      );
    }

    throw CropGuardApiException(
      'Failed to request upload URL: ${response.statusCode}',
      statusCode: response.statusCode,
    );
  }

  Future<void> _uploadImage({
    required _UploadUrlResponse upload,
    required File imageFile,
  }) async {
    final bytes = await imageFile.readAsBytes();
    final response = await http.put(
      Uri.parse(upload.uploadUrl),
      headers: {
        'Content-Type': _contentTypeForPath(imageFile.path),
      },
      body: bytes,
    );

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw CropGuardApiException(
        'Failed to upload image: ${response.statusCode}',
        statusCode: response.statusCode,
      );
    }
  }

  void _requireAuthToken() {
    if (getAuthToken().trim().isEmpty) {
      throw CropGuardApiException('Farmer sign-in is required to sync CropGuard data.');
    }
  }

  String _contentTypeForPath(String filePath) {
    final lower = filePath.toLowerCase();
    if (lower.endsWith('.png')) {
      return 'image/png';
    }
    if (lower.endsWith('.webp')) {
      return 'image/webp';
    }
    return 'image/jpeg';
  }

  /// Submit a farmer self-scan detection.
  ///
  /// Uploads the image to object storage first, then creates a detection
  /// record using the backend's current contract.
  Future<Detection> submitDetection({
    required String farmerId,
    required String diseaseLabel,
    required String severity,
    required double confidence,
    required File imageFile,
    double? gpsLat,
    double? gpsLng,
  }) async {
    _requireAuthToken();
    if (farmerId.trim().isEmpty) {
      throw CropGuardApiException('Farmer profile is required before submitting a CropGuard scan.');
    }

    final upload = await _requestUploadUrl();
    await _uploadImage(upload: upload, imageFile: imageFile);

    final body = {
      'farmer_id': farmerId,
      'image_r2_key': upload.key,
      'disease_label': diseaseLabel,
      'severity': severity,
      'confidence': double.parse(confidence.toStringAsFixed(4)),
      if (gpsLat != null) 'gps_lat': gpsLat,
      if (gpsLng != null) 'gps_lng': gpsLng,
    };

    final response = await http.post(
      Uri.parse('$baseUrl/cropguard/detections/'),
      headers: _headers,
      body: jsonEncode(body),
    );

    if (response.statusCode == 201) {
      return Detection.fromJson(
        jsonDecode(response.body) as Map<String, dynamic>,
      );
    }
    throw CropGuardApiException(
      'Failed to submit detection: ${response.statusCode}',
      statusCode: response.statusCode,
    );
  }

  /// Fetch the authenticated farmer's own detection history.
  Future<List<Detection>> getMyDetections() async {
    _requireAuthToken();

    final response = await http.get(
      Uri.parse('$baseUrl/cropguard/detections/my-detections/'),
      headers: _headers,
    );

    if (response.statusCode == 200) {
      final data = jsonDecode(response.body) as List<dynamic>;
      return data
          .cast<Map<String, dynamic>>()
          .map(Detection.fromJson)
          .toList();
    }
    throw CropGuardApiException(
      'Failed to fetch detections: ${response.statusCode}',
      statusCode: response.statusCode,
    );
  }
}

class CropGuardApiException implements Exception {

  CropGuardApiException(this.message, {this.statusCode});
  final String message;
  final int? statusCode;

  @override
  String toString() => 'CropGuardApiException: $message';
}

class _UploadUrlResponse {
  const _UploadUrlResponse({
    required this.uploadUrl,
    required this.key,
  });

  factory _UploadUrlResponse.fromJson(Map<String, dynamic> json) => _UploadUrlResponse(
      uploadUrl: json['upload_url'] as String,
      key: json['key'] as String,
    );

  final String uploadUrl;
  final String key;
}
