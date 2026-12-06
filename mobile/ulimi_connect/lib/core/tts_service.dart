import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';

/// Text-to-Speech service for reading content aloud.
/// 
/// Supports multiple languages including English and Bemba.
class TtsService {
  factory TtsService() => _instance;
  
  TtsService._internal() {
    _initializeTts();
  }
  static final TtsService _instance = TtsService._internal();

  final FlutterTts _tts = FlutterTts();
  bool _isInitialized = false;
  bool _isSpeaking = false;

  bool get isSpeaking => _isSpeaking;

  Future<void> _initializeTts() async {
    if (_isInitialized) return;

    try {
      // Set default language to English
      await _tts.setLanguage('en-US');
      
      // Set speech rate (0.0 to 1.0, default 0.5)
      await _tts.setSpeechRate(0.45);
      
      // Set volume (0.0 to 1.0)
      await _tts.setVolume(1);
      
      // Set pitch (0.5 to 2.0, default 1.0)
      await _tts.setPitch(1);

      // Set up handlers
      _tts
        ..setStartHandler(() {
          _isSpeaking = true;
          debugPrint('[TTS] Started speaking');
        })
        ..setCompletionHandler(() {
          _isSpeaking = false;
          debugPrint('[TTS] Completed speaking');
        })
        ..setErrorHandler((msg) {
          _isSpeaking = false;
          debugPrint('[TTS] Error: $msg');
        })
        ..setCancelHandler(() {
          _isSpeaking = false;
          debugPrint('[TTS] Cancelled');
        });

      _isInitialized = true;
      debugPrint('[TTS] Initialized successfully');
    } on Exception catch (e) {
      debugPrint('[TTS] Initialization error: $e');
    }
  }

  /// Speak the given text
  Future<void> speak(String text, {String? language}) async {
    if (!_isInitialized) {
      await _initializeTts();
    }

    if (text.trim().isEmpty) {
      debugPrint('[TTS] Empty text, skipping');
      return;
    }

    try {
      // Stop any ongoing speech
      await stop();

      // Set language if specified
      if (language != null) {
        await _tts.setLanguage(language);
      }

      debugPrint('[TTS] Speaking: ${text.substring(0, text.length > 50 ? 50 : text.length)}...');
      await _tts.speak(text);
    } on Exception catch (e) {
      debugPrint('[TTS] Speak error: $e');
    }
  }

  /// Stop current speech
  Future<void> stop() async {
    if (_isSpeaking) {
      try {
        await _tts.stop();
        _isSpeaking = false;
      } on Exception catch (e) {
        debugPrint('[TTS] Stop error: $e');
      }
    }
  }

  /// Pause current speech
  Future<void> pause() async {
    if (_isSpeaking) {
      try {
        await _tts.pause();
      } on Exception catch (e) {
        debugPrint('[TTS] Pause error: $e');
      }
    }
  }

  /// Get available languages
  Future<List<dynamic>> getLanguages() async {
    try {
      final languages = await _tts.getLanguages;
      return languages is List<dynamic> ? languages : <dynamic>[];
    } on Exception catch (e) {
      debugPrint('[TTS] Get languages error: $e');
      return [];
    }
  }

  /// Set speech rate (0.0 to 1.0)
  Future<void> setSpeechRate(double rate) async {
    try {
      await _tts.setSpeechRate(rate);
    } on Exception catch (e) {
      debugPrint('[TTS] Set speech rate error: $e');
    }
  }

  /// Set volume (0.0 to 1.0)
  Future<void> setVolume(double volume) async {
    try {
      await _tts.setVolume(volume);
    } on Exception catch (e) {
      debugPrint('[TTS] Set volume error: $e');
    }
  }

  /// Set pitch (0.5 to 2.0)
  Future<void> setPitch(double pitch) async {
    try {
      await _tts.setPitch(pitch);
    } on Exception catch (e) {
      debugPrint('[TTS] Set pitch error: $e');
    }
  }

  /// Dispose TTS resources
  void dispose() {
    _tts.stop();
  }
}

/// Helper functions for common TTS use cases

/// Speak farmer ID details
Future<void> speakFarmerIdDetails({
  required String name,
  required String nrc,
  required String camp,
  required String district,
  required bool isVerified,
  String language = 'en-US',
}) async {
  final text = '''
Your Ulimi Connect Identity Card.
Name: $name.
National Registration Card: $nrc.
Camp: $camp Camp.
District: $district.
Verification Status: ${isVerified ? 'Verified' : 'Pending verification'}.
''';
  
  await TtsService().speak(text, language: language);
}

/// Speak payment receipt
Future<void> speakPaymentReceipt({
  required String amount,
  required String date,
  required String method,
  required String reference,
  String language = 'en-US',
}) async {
  final text = '''
Payment receipt.
Amount: $amount.
Date: $date.
Payment method: $method.
Reference number: $reference.
''';
  
  await TtsService().speak(text, language: language);
}

/// Speak CropGuard advisory
Future<void> speakCropGuardAdvisory({
  required String diseaseName,
  required String confidence,
  required String severity,
  required String advisory,
  String language = 'en-US',
}) async {
  final text = '''
CropGuard Detection Result.
Disease detected: $diseaseName.
Confidence: $confidence percent.
Severity: $severity.
Advisory: $advisory
''';
  
  await TtsService().speak(text, language: language);
}
