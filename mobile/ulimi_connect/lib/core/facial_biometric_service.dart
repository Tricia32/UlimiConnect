import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/foundation.dart';

import 'api_client.dart';

/// Facial biometric service for the Farmer App.
///
/// Handles self-enrollment, identity verification, and liveness detection.
/// Uses MobileFaceNet (TFLite) for embedding extraction and communicates
/// with the Ulimi Connect backend for enrollment and verification.
class FacialBiometricService {
  factory FacialBiometricService() => _instance;

  FacialBiometricService._internal();

  static final FacialBiometricService _instance =
      FacialBiometricService._internal();

  static const int _embeddingDim = 512;

  // ──────────────────────────────────────────────────────────────────────
  // TFLite Interpreter
  // ──────────────────────────────────────────────────────────────────────

  /// Wraps TFLite inference.  In production, replace this stub with
  /// `tflite_flutter` interpreter calls against MobileFaceNet.
  ///
  /// Expected input:  112×112 RGB image, preprocessed and normalised.
  /// Expected output: list<double> of length 512.
  ///
  /// STUB: Returns a pseudorandom 512-dim embedding for development.
  /// Replace with real TFLite inference before deploying.
  Future<List<double>> _extractFaceEmbedding(Uint8List faceImageBytes) async {
    // TODO(production): load MobileFaceNet TFLite model and run inference:
    //
    //   import 'package:tflite_flutter/tflite_flutter.dart';
    //   final interpreter = await Interpreter.fromAsset('mobilefacenet.tflite');
    //   final input = _preprocessImage(faceImageBytes); // resize → 112×112
    //   final output = Float32List(512);
    //   interpreter.run(input, output);
    //   return output.toList();

    // STUB: 512-dim pseudorandom embedding (same face yields same values).
    final hash = _simpleHash(faceImageBytes);
    final values = <double>[];
    for (var i = 0; i < _embeddingDim; i++) {
      final raw = ((hash * (i + 1)) % 1000) / 1000.0;
      values.add(raw * 2.0 - 1.0); // range [-1, 1]
    }
    final l2 = _l2Norm(values);
    if (l2 > 0) {
      for (var i = 0; i < values.length; i++) {
        values[i] /= l2;
      }
    }
    return values;
  }

  /// Extract a 512-dim enrollment template from a live camera frame.
  Future<List<double>> extractEnrollmentEmbedding(
    Uint8List faceImageBytes,
  ) async => _extractFaceEmbedding(faceImageBytes);

  int _simpleHash(Uint8List bytes) {
    var h = 0;
    for (final b in bytes) {
      h = ((h << 5) - h) + b;
      h |= 0; // 32-bit
    }
    return h.abs();
  }

  double _l2Norm(List<double> v) {
    double sum = 0;
    for (final x in v) {
      sum += x * x;
    }
    return sum > 0 ? math.sqrt(sum) : 0;
  }

  // ──────────────────────────────────────────────────────────────────────
  // Liveness Detection
  // ──────────────────────────────────────────────────────────────────────

  /// Runs a simple blink-detection liveness check using two frames.
  ///
  /// Returns true if a blink is detected between [frame1] and [frame2].
  /// In production, use ML Kit's face detection to measure Eye Open
  /// Probability on both frames.
  static Future<bool> detectBlink(
    Uint8List frame1,
    Uint8List frame2,
  ) async {
    // STUB: In production, use Google ML Kit Face Detection.
    // Compare eyeOpenProbability between the two frames.
    // Return true if frame1 has eyes open and frame2 has eyes closed.
    //
    // For now, always passes (development convenience).
    return true;
  }

  // ──────────────────────────────────────────────────────────────────────
  // API methods
  // ──────────────────────────────────────────────────────────────────────

  /// Self-enroll: send a 512-dim embedding to POST /farmers/{id}/biometric-enroll/.
  Future<Map<String, dynamic>> enroll({
    required String farmerId,
    required String accessToken,
    required List<double> embedding,
  }) async {
    final client = ApiClient(accessToken: accessToken);
    final response = await client.post(
      'api/v1/farmers/$farmerId/biometric-enroll/',
      body: {'embedding': embedding},
    );
    if (response.statusCode != 201) {
      throw FacialBiometricException(
        'Enrollment failed: ${response.statusCode} ${response.data}',
      );
    }
    return response.data as Map<String, dynamic>;
  }

  /// Verify a probe embedding against a farmer by NRC.
  Future<Map<String, dynamic>> verifyByIdentity({
    required String nrcNumber,
    required String accessToken,
    required List<double> embedding,
  }) async {
    final client = ApiClient(accessToken: accessToken);
    final response = await client.post(
      'api/v1/biometric/verify/',
      body: {
        'nrc_number': nrcNumber,
        'embedding': embedding,
      },
    );
    if (response.statusCode != 200) {
      throw FacialBiometricException(
        'Verification failed: ${response.statusCode}',
      );
    }
    return response.data as Map<String, dynamic>;
  }

  // ──────────────────────────────────────────────────────────────────────
  // High-level flows
  // ──────────────────────────────────────────────────────────────────────

  /// Full self-enrollment flow: capture face, extract embedding, send to API.
  Future<Map<String, dynamic>> performSelfEnrollment({
    required String farmerId,
    required String accessToken,
    required Uint8List faceImageBytes,
  }) async {
    debugPrint('[FacialBiometric] Extracting embedding from face image...');
    final embedding = await _extractFaceEmbedding(faceImageBytes);
    debugPrint('[FacialBiometric] Embedding extracted (${embedding.length}d)');

    debugPrint('[FacialBiometric] Enrolling farmer $farmerId...');
    return enroll(
      farmerId: farmerId,
      accessToken: accessToken,
      embedding: embedding,
    );
  }

  /// Full verification flow: capture face, extract embedding, check against server.
  Future<Map<String, dynamic>> performVerification({
    required String nrcNumber,
    required String accessToken,
    required Uint8List faceImageBytes,
  }) async {
    debugPrint('[FacialBiometric] Extracting embedding for verification...');
    final embedding = await _extractFaceEmbedding(faceImageBytes);

    debugPrint('[FacialBiometric] Verifying NRC $nrcNumber...');
    return verifyByIdentity(
      nrcNumber: nrcNumber,
      accessToken: accessToken,
      embedding: embedding,
    );
  }
}

class FacialBiometricException implements Exception {
  FacialBiometricException(this.message);
  final String message;

  @override
  String toString() => 'FacialBiometricException: $message';
}
