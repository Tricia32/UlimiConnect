import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/services.dart' show rootBundle;
import 'package:tflite_flutter/tflite_flutter.dart';

class TFLiteService {
  Interpreter? _interpreter;
  List<String>? _labels;
  Map<String, dynamic>? _advisories;

  static const int inputSize = 224;
  static const double confidenceThreshold = 0.85;

  /// Minimum fraction of green-ish pixels for a valid leaf image.
  static const double _minGreenRatio = 0.08;
  /// Minimum colour-channel standard deviation (rejects solid-colour surfaces).
  static const double _minColourStdDev = 25;
  /// The top prediction must beat the runner-up by at least this margin.
  static const double _minMargin = 0.15;

  bool get isLoaded => _interpreter != null && _labels != null;

  Future<void> loadModel() async {
    if (isLoaded) {
      return;
    }

    try {
      final options = InterpreterOptions()..threads = 2;
      _interpreter = await Interpreter.fromAsset(
        'assets/cropguard_v1.tflite',
        options: options,
      );

      final labelsRaw = await rootBundle.loadString('assets/cropguard_labels.txt');
      _labels = labelsRaw
          .split('\n')
          .map((line) => line.trim())
          .where((line) => line.isNotEmpty)
          .toList();

      final advisoriesRaw =
          await rootBundle.loadString('assets/cropguard_advisories.json');
      _advisories = jsonDecode(advisoriesRaw) as Map<String, dynamic>;
    } on Exception catch (e) {
      throw Exception('Failed to load CropGuard model: $e');
    }
  }

  Future<DetectionResult> classify(File imageFile) async {
    if (!isLoaded) {
      await loadModel();
    }

    final rawBytes = await imageFile.readAsBytes();
    final codec = await ui.instantiateImageCodec(
      rawBytes,
      targetWidth: inputSize,
      targetHeight: inputSize,
    );
    final frameInfo = await codec.getNextFrame();
    final image = frameInfo.image;
    final byteData = await image.toByteData();
    if (byteData == null) {
      throw Exception('Could not decode image bytes.');
    }

    final pixels = byteData.buffer.asUint8List();

    // ── Pre-check: reject images that don't look like a leaf ──
    final preCheck = _leafLikenessCheck(pixels, inputSize);
    if (!preCheck.passed) {
      return DetectionResult.notALeaf(reason: preCheck.reason);
    }

    final input = Float32List(1 * inputSize * inputSize * 3);
    var inputIndex = 0;
    for (var i = 0; i < inputSize * inputSize; i++) {
      input[inputIndex++] = pixels[i * 4] / 255.0;
      input[inputIndex++] = pixels[i * 4 + 1] / 255.0;
      input[inputIndex++] = pixels[i * 4 + 2] / 255.0;
    }

    final inputTensor = input.reshape([1, inputSize, inputSize, 3]);
    final output = List.filled(_labels!.length, 0).reshape([1, _labels!.length]);
    _interpreter!.run(inputTensor, output);

    final probabilities = (output[0] as List).cast<double>();
    var bestIndex = 0;
    var bestConfidence = 0.0;
    var secondBest = 0.0;
    for (var i = 0; i < probabilities.length; i++) {
      if (probabilities[i] > bestConfidence) {
        secondBest = bestConfidence;
        bestConfidence = probabilities[i];
        bestIndex = i;
      } else if (probabilities[i] > secondBest) {
        secondBest = probabilities[i];
      }
    }

    // Reject if confidence is too low
    if (bestConfidence < confidenceThreshold) {
      return DetectionResult.uncertain(confidence: bestConfidence);
    }

    // Reject if the model is unsure between classes (small margin)
    if ((bestConfidence - secondBest) < _minMargin) {
      return DetectionResult.uncertain(confidence: bestConfidence);
    }

    final label = _labels![bestIndex];
    final advisoryEntry = _advisories?[label] as Map<String, dynamic>?;
    return DetectionResult.fromLabel(label, bestConfidence, advisoryEntry);
  }

  /// Analyses raw RGBA pixel data for leaf-like colour properties.
  ///
  /// Returns [_PreCheckResult.pass] when the image has enough green-ish
  /// pixels and sufficient colour variance (i.e. it's not a plain wall).
  static _PreCheckResult _leafLikenessCheck(Uint8List rgba, int size) {
    final totalPixels = size * size;
    var greenCount = 0;
    double rSum = 0;
    double gSum = 0;
    double bSum = 0;
    double rSqSum = 0;
    double gSqSum = 0;
    double bSqSum = 0;

    for (var i = 0; i < totalPixels; i++) {
      final r = rgba[i * 4];
      final g = rgba[i * 4 + 1];
      final b = rgba[i * 4 + 2];

      rSum += r; gSum += g; bSum += b;
      rSqSum += r * r; gSqSum += g * g; bSqSum += b * b;

      // A pixel is "green-ish" when green dominates red and blue
      if (g > r && g > b && g > 50) {
        greenCount++;
      }
    }

    final greenRatio = greenCount / totalPixels;

    // Standard deviation across all pixels per channel
    final n = totalPixels.toDouble();
    final rStd = _std(rSum, rSqSum, n);
    final gStd = _std(gSum, gSqSum, n);
    final bStd = _std(bSum, bSqSum, n);
    final avgStd = (rStd + gStd + bStd) / 3.0;

    if (avgStd < _minColourStdDev) {
      return _PreCheckResult.fail(
        'The image looks like a solid surface. '
        'Please point the camera at a maize leaf.',
      );
    }

    if (greenRatio < _minGreenRatio) {
      return _PreCheckResult.fail(
        'No leaf detected in the image. '
        'Please take a close-up photo of a maize leaf.',
      );
    }

    return _PreCheckResult.pass();
  }

  static double _std(double sum, double sqSum, double n) {
    final mean = sum / n;
    final variance = (sqSum / n) - (mean * mean);
    return variance > 0 ? math.sqrt(variance) : 0;
  }

  void dispose() {
    _interpreter?.close();
    _interpreter = null;
  }
}

class DetectionResult {

  const DetectionResult({
    required this.label,
    required this.confidence,
    required this.severity,
    required this.diseaseName,
    required this.cropName,
    required this.advisory,
    required this.isUncertain,
  });

  factory DetectionResult.uncertain({required double confidence}) => DetectionResult(
      label: 'UNCERTAIN',
      confidence: confidence,
      severity: 'UNKNOWN',
      diseaseName: 'Unable to identify disease',
      cropName: '',
      advisory: 'Please retake the photo in good lighting, focusing on a single maize leaf. '
          'If the problem persists, contact your Camp Extension Officer.',
      isUncertain: true,
    );

  factory DetectionResult.notALeaf({required String reason}) => DetectionResult(
      label: 'NOT_A_LEAF',
      confidence: 0,
      severity: 'UNKNOWN',
      diseaseName: 'No maize leaf detected',
      cropName: '',
      advisory: reason,
      isUncertain: true,
    );

  factory DetectionResult.fromLabel(
    String label,
    double confidence,
    Map<String, dynamic>? advisoryEntry,
  ) {
    final advisory = advisoryEntry?['advisory'] as String? ?? 'No advisory available.';
    final severity = advisoryEntry?['severity'] as String? ?? 'UNKNOWN';
    final crop = advisoryEntry?['crop'] as String? ?? '';

    var diseaseName = label;
    var cropName = crop;
    final parenMatch = RegExp(r'\((.+?)\)').firstMatch(label);
    if (parenMatch != null) {
      cropName = parenMatch.group(1) ?? crop;
      diseaseName = label.replaceAll(parenMatch.group(0)!, '').trim();
    }

    return DetectionResult(
      label: label,
      confidence: confidence,
      severity: severity,
      diseaseName: diseaseName,
      cropName: cropName,
      advisory: advisory,
      isUncertain: false,
    );
  }
  final String label;
  final double confidence;
  final String severity;
  final String diseaseName;
  final String cropName;
  final String advisory;
  final bool isUncertain;
}

/// Result of the leaf-likeness pre-check.
class _PreCheckResult {

  const _PreCheckResult._(this.passed, this.reason);

  factory _PreCheckResult.pass() => const _PreCheckResult._(true, '');
  factory _PreCheckResult.fail(String reason) => _PreCheckResult._(false, reason);
  final bool passed;
  final String reason;
}
