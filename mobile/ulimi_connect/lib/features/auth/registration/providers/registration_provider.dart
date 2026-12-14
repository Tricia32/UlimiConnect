import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../../../../core/api_client.dart';
import '../../../../core/error/app_exception.dart';
import '../models/registration_draft.dart';

class RegistrationNotifier extends ChangeNotifier {
  RegistrationNotifier(this._apiClient);

  final ApiClient _apiClient;
  RegistrationDraft _draft = RegistrationDraft.empty;

  RegistrationDraft get draft => _draft;

  // ── Step 1: Phone + Password ──────────────────────────

  void updatePhonePassword({
    String? phoneNumber,
    String? password,
  }) {
    _draft = _draft.copyWith(
      phoneNumber: phoneNumber,
      password: password,
    );
    notifyListeners();
  }

  // ── Step 2: OTP Verification ──────────────────────────

  /// Request signup OTP. Caches password server-side via Redis.
  /// Returns `{'success': bool, 'error': String?}`.
  Future<Map<String, dynamic>> requestOtp(String phoneNumber) async {
    try {
      final number = _withZambiaPrefix(phoneNumber);
      final response = await _apiClient.post(
        '/api/v1/auth/signup/otp/request/',
        body: {
          'phone_number': number,
          'password': _draft.password ?? '',
        },
      );
      if (response.ok) {
        return {'success': true, 'error': null};
      }
      final errorMsg = ErrorHandler.parseHttpErrorBody(
        response.data,
        statusCode: response.statusCode,
      );
      return {'success': false, 'error': errorMsg};
    } catch (e) {
      return {'success': false, 'error': ErrorHandler.mapException(e).message};
    }
  }

  /// Verify signup OTP.
  Future<Map<String, dynamic>> verifyOtp(
    String phoneNumber,
    String otp,
  ) async {
    try {
      final number = _withZambiaPrefix(phoneNumber);
      final response = await _apiClient.post(
        '/api/v1/auth/signup/otp/verify/',
        body: {'phone_number': number, 'otp': otp},
      );
      if (response.ok) {
        _draft = _draft.copyWith(otpVerified: true);
        return {'success': true, 'error': null};
      }
      return {
        'success': false,
        'error': ErrorHandler.parseHttpErrorBody(
          response.data,
          statusCode: response.statusCode,
        ),
      };
    } catch (e) {
      return {'success': false, 'error': ErrorHandler.mapException(e).message};
    }
  }

  // ── Step 3: Personal Details ──────────────────────────

  void updatePersonalDetails({
    String? firstName,
    String? lastName,
    String? gender,
    DateTime? dateOfBirth,
    String? nrcNumber,
  }) {
    _draft = _draft.copyWith(
      firstName: firstName,
      lastName: lastName,
      gender: gender,
      dateOfBirth: dateOfBirth,
      nrcNumber: nrcNumber,
    );
    notifyListeners();
  }

  // ── Step 4: Face ID ────────────────────────────────────

  void updateFaceVerification({
    required List<double> faceEmbedding,
    String faceCaptureMethod = 'live_camera',
  }) {
    _draft = _draft.copyWith(
      faceEmbedding: faceEmbedding,
      faceCaptureMethod: faceCaptureMethod,
    );
    notifyListeners();
  }

  // ── Step 5: Location ────────────────────────────────────

  /// Fetch all provinces from the API.
  Future<List<Map<String, dynamic>>> fetchProvinces() async {
    final response = await _apiClient.get('/api/v1/locations/provinces/');
    if (response.ok && response.data is List) {
      return (response.data as List).cast<Map<String, dynamic>>();
    }
    return [];
  }

  /// Fetch districts for a given province UUID.
  Future<List<Map<String, dynamic>>> fetchDistricts(
      String provinceId) async {
    final response = await _apiClient.get(
      '/api/v1/locations/districts/',
      queryParams: {'province_id': provinceId},
    );
    if (response.ok && response.data is List) {
      return (response.data as List).cast<Map<String, dynamic>>();
    }
    return [];
  }

  /// Fetch camps for a given district UUID.
  Future<List<Map<String, dynamic>>> fetchCamps(String districtId) async {
    final response = await _apiClient.get(
      '/api/v1/locations/camps/',
      queryParams: {'district_id': districtId},
    );
    if (response.ok && response.data is List) {
      return (response.data as List).cast<Map<String, dynamic>>();
    }
    return [];
  }

  void updateContactLocation({
    String? provinceId,
    String? province,
    String? districtId,
    String? district,
    String? campId,
    String? campExtension,
    String? village,
    String? ward,
  }) {
    _draft = _draft.copyWith(
      provinceId: provinceId,
      province: province,
      districtId: districtId,
      district: district,
      campId: campId,
      campExtension: campExtension,
      village: village,
      ward: ward,
    );
    notifyListeners();
  }

  // ── Step 6: Farm Details ───────────────────────────────

  void updateFarmDetails({
    String? farmingType,
    String? totalLandHectares,
    String? cultivatedHectares,
    String? primaryCrop,
    List<String>? secondaryCrops,
    double? latitude,
    double? longitude,
  }) {
    _draft = _draft.copyWith(
      farmingType: farmingType,
      totalLandHectares: totalLandHectares,
      cultivatedHectares: cultivatedHectares,
      primaryCrop: primaryCrop,
      secondaryCrops: secondaryCrops,
      latitude: latitude,
      longitude: longitude,
    );
    notifyListeners();
  }

  // ── Step 7: Payout ─────────────────────────────────────

  void updatePaymentDetails({
    String? payoutMethod,
    String? email,
    String? mobileMoneyNumber,
    String? bankName,
    String? bankAccountNumber,
  }) {
    _draft = _draft.copyWith(
      payoutMethod: payoutMethod,
      email: email,
      mobileMoneyNumber: mobileMoneyNumber,
      bankName: bankName,
      bankAccountNumber: bankAccountNumber,
    );
    notifyListeners();
  }

  // ── Photo ────────────────────────────────────────────────

  void updatePhoto({File? photoFile, String? photoUrl}) {
    _draft = _draft.copyWith(photoFile: photoFile, photoUrl: photoUrl);
    notifyListeners();
  }

  void updateNrcPhotos({
    File? nrcFrontPhotoFile,
    String? nrcFrontPhotoName,
    File? nrcBackPhotoFile,
    String? nrcBackPhotoName,
  }) {
    _draft = _draft.copyWith(
      nrcFrontPhotoFile: nrcFrontPhotoFile,
      nrcFrontPhotoName: nrcFrontPhotoName,
      nrcBackPhotoFile: nrcBackPhotoFile,
      nrcBackPhotoName: nrcBackPhotoName,
    );
    notifyListeners();
  }

  // ── Step state ──────────────────────────────────────────

  void setStep(int step) {
    _draft = _draft.copyWith(currentStep: step);
    notifyListeners();
  }

  void reset() {
    _draft = RegistrationDraft.empty;
    notifyListeners();
  }

  /// Check if an NRC number already exists.
  Future<bool> checkNrcDuplicate(String nrcNumber) async {
    try {
      final response = await _apiClient.post(
        '/farmers/check-nrc/',
        body: {'nrc_number': nrcNumber},
      );
      if (response.ok) {
        final body = response.map;
        return body['exists'] == true || body['duplicate'] == true;
      }
      return false;
    } catch (_) {
      return false;
    }
  }

  /// Upload photo to presigned R2 URL.
  Future<String?> uploadPhoto(File photoFile) async {
    try {
      final urlResponse = await _apiClient.get('/farmers/photo-upload-url/');
      if (!urlResponse.ok) return null;
      final urlData = urlResponse.map;
      final uploadUrl = urlData['upload_url'] as String?;
      if (uploadUrl == null) return null;

      final bytes = await photoFile.readAsBytes();
      final httpClient = http.Client();
      try {
        final uploadResponse = await httpClient.put(
          Uri.parse(uploadUrl),
          headers: {'Content-Type': 'image/jpeg'},
          body: bytes,
        );
        if (uploadResponse.statusCode >= 200 &&
            uploadResponse.statusCode < 300) {
          return urlData['photo_url'] as String?;
        }
      } finally {
        httpClient.close();
      }
    } catch (_) {}
    return null;
  }

  /// Upload NRC photo to anonymous presigned R2 URL.
  /// Returns the R2 key on success, null on failure.
  Future<String?> _uploadNrcPhoto(File photoFile, String side) async {
    try {
      // Request anonymous presigned URL for this side.
      final urlResponse = await _apiClient.get(
        '/api/v1/auth/nrc-upload-url/?side=$side',
      );
      if (!urlResponse.ok) return null;
      final urlData = urlResponse.map;
      final uploadUrl = urlData['upload_url'] as String?;
      final key = urlData['key'] as String?;
      if (uploadUrl == null || key == null) return null;

      final bytes = await photoFile.readAsBytes();
      final httpClient = http.Client();
      try {
        final uploadResponse = await httpClient.put(
          Uri.parse(uploadUrl),
          headers: {'Content-Type': 'image/jpeg'},
          body: bytes,
        );
        if (uploadResponse.statusCode >= 200 &&
            uploadResponse.statusCode < 300) {
          return key;
        }
      } finally {
        httpClient.close();
      }
    } catch (_) {}
    return null;
  }

  /// Submit to `/auth/farmer-signup/` (web-compatible public endpoint).
  Future<Map<String, dynamic>> submitRegistration() async {
    try {
      // Upload NRC photos first if present.
      if (_draft.nrcFrontPhotoFile != null &&
          _draft.nrcFrontImageKey == null) {
        final key = await _uploadNrcPhoto(
            _draft.nrcFrontPhotoFile!, 'front',);
        if (key != null) {
          _draft = _draft.copyWith(
            nrcFrontImageKey: key,
            nrcFrontPhotoName: 'nrc-front.jpg',
          );
        }
      }
      if (_draft.nrcBackPhotoFile != null &&
          _draft.nrcBackImageKey == null) {
        final key = await _uploadNrcPhoto(
            _draft.nrcBackPhotoFile!, 'back',);
        if (key != null) {
          _draft = _draft.copyWith(
            nrcBackImageKey: key,
            nrcBackPhotoName: 'nrc-back.jpg',
          );
        }
      }
      var photoUrl = _draft.photoUrl;
      if (_draft.photoFile != null && photoUrl == null) {
        photoUrl = await uploadPhoto(_draft.photoFile!);
        if (photoUrl != null) {
          _draft = _draft.copyWith(photoUrl: photoUrl);
        }
      }

      final payload = _draft.toSubmissionPayload();
      final response =
          await _apiClient.post('/api/v1/auth/farmer-signup/', body: payload);

      if (response.ok) {
        final body = response.map;
        // Prefer the human-readable farmer code
        final farmerCode = body['farmer_id_display']?.toString()
            ?? body['farmer_id']?.toString()
            ?? body['id']?.toString()
            ?? '';
        return {
          'success': true,
          'farmerId': farmerCode,
          'error': null,
        };
      }
      return {
        'success': false,
        'farmerId': '',
        'error': ErrorHandler.parseHttpErrorBody(
          response.data,
          statusCode: response.statusCode,
        ),
      };
    } catch (e) {
      return {
        'success': false,
        'farmerId': '',
        'error': ErrorHandler.mapException(e).message,
      };
    }
  }

  String _withZambiaPrefix(String number) {
    final trimmed = number.trim().replaceAll(RegExp(r'[\s-]+'), '');
    if (trimmed.isEmpty) return '';
    if (trimmed.startsWith('+2600') && trimmed.length == 14) {
      return '+260${trimmed.substring(5)}';
    }
    if (trimmed.startsWith('2600') && trimmed.length == 13) {
      return '+260${trimmed.substring(4)}';
    }
    if (trimmed.startsWith('0') && trimmed.length == 10) {
      return '+260${trimmed.substring(1)}';
    }
    if (trimmed.startsWith('+')) return trimmed;
    if (trimmed.startsWith('260')) return '+$trimmed';
    return '+260$trimmed';
  }
}
