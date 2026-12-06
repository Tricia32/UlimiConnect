import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:local_auth/local_auth.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Biometric authentication service for fingerprint/face recognition login.
class BiometricService {
  factory BiometricService() => _instance;
  
  BiometricService._internal();
  static final BiometricService _instance = BiometricService._internal();

  final LocalAuthentication _auth = LocalAuthentication();
  
  static const String _biometricEnabledKey = 'biometric_enabled';
  static const String _lastAuthenticatedUserKey = 'last_authenticated_user';

  /// Check if device supports biometric authentication
  Future<bool> isDeviceSupported() async {
    try {
      return await _auth.isDeviceSupported();
    } on Exception catch (e) {
      debugPrint('[Biometric] Device support check failed: $e');
      return false;
    }
  }

  /// Check if biometric authentication is available (device supports + enrolled)
  Future<bool> canAuthenticate() async {
    try {
      return await _auth.canCheckBiometrics;
    } on Exception catch (e) {
      debugPrint('[Biometric] Can authenticate check failed: $e');
      return false;
    }
  }

  /// Get list of available biometric types
  Future<List<BiometricType>> getAvailableBiometrics() async {
    try {
      return await _auth.getAvailableBiometrics();
    } on Exception catch (e) {
      debugPrint('[Biometric] Get available biometrics failed: $e');
      return [];
    }
  }

  /// Authenticate using biometrics
  Future<bool> authenticate({
    String reason = 'Please authenticate to access your account',
    bool useErrorDialogs = true,
    bool stickyAuth = true,
  }) async {
    try {
      final canAuth = await canAuthenticate();
      if (!canAuth) {
        debugPrint('[Biometric] Cannot authenticate - biometrics not available');
        return false;
      }

      final authenticated = await _auth.authenticate(
        localizedReason: reason,
        options: AuthenticationOptions(
          useErrorDialogs: useErrorDialogs,
          stickyAuth: stickyAuth,
          biometricOnly: true,
        ),
      );

      debugPrint('[Biometric] Authentication result: $authenticated');
      return authenticated;
    } on PlatformException catch (e) {
      debugPrint('[Biometric] Authentication error: ${e.code} - ${e.message}');
      return false;
    } on Exception catch (e) {
      debugPrint('[Biometric] Authentication failed: $e');
      return false;
    }
  }

  /// Check if biometric login is enabled for the app
  Future<bool> isBiometricEnabled() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getBool(_biometricEnabledKey) ?? false;
    } on Exception catch (e) {
      debugPrint('[Biometric] Check enabled failed: $e');
      return false;
    }
  }

  /// Enable biometric login
  Future<void> enableBiometric(String userId) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(_biometricEnabledKey, true);
      await prefs.setString(_lastAuthenticatedUserKey, userId);
      debugPrint('[Biometric] Biometric login enabled for user: $userId');
    } on Exception catch (e) {
      debugPrint('[Biometric] Enable biometric failed: $e');
      rethrow;
    }
  }

  /// Disable biometric login
  Future<void> disableBiometric() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(_biometricEnabledKey, false);
      await prefs.remove(_lastAuthenticatedUserKey);
      debugPrint('[Biometric] Biometric login disabled');
    } on Exception catch (e) {
      debugPrint('[Biometric] Disable biometric failed: $e');
      rethrow;
    }
  }

  /// Get the last authenticated user ID
  Future<String?> getLastAuthenticatedUser() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getString(_lastAuthenticatedUserKey);
    } on Exception catch (e) {
      debugPrint('[Biometric] Get last user failed: $e');
      return null;
    }
  }

  /// Get user-friendly biometric type name
  String getBiometricTypeName(List<BiometricType> types) {
    if (types.isEmpty) return 'Biometric';
    
    if (types.contains(BiometricType.face)) {
      return 'Face ID';
    } else if (types.contains(BiometricType.fingerprint)) {
      return 'Fingerprint';
    } else if (types.contains(BiometricType.iris)) {
      return 'Iris';
    } else if (types.contains(BiometricType.strong)) {
      return 'Biometric';
    } else {
      return 'Biometric';
    }
  }

  /// Stop authentication (cancel ongoing authentication)
  Future<void> stopAuthentication() async {
    try {
      await _auth.stopAuthentication();
    } on Exception catch (e) {
      debugPrint('[Biometric] Stop authentication failed: $e');
    }
  }
}

/// Helper extension for biometric type display
extension BiometricTypeExtension on BiometricType {
  String get displayName {
    switch (this) {
      case BiometricType.face:
        return 'Face ID';
      case BiometricType.fingerprint:
        return 'Fingerprint';
      case BiometricType.iris:
        return 'Iris';
      case BiometricType.strong:
        return 'Strong Biometric';
      case BiometricType.weak:
        return 'Weak Biometric';
    }
  }

  IconData get icon => switch (this) {
        BiometricType.face => Icons.face,
        BiometricType.fingerprint => Icons.fingerprint,
        BiometricType.iris => Icons.remove_red_eye,
        BiometricType.strong || BiometricType.weak => Icons.security,
      };
}
