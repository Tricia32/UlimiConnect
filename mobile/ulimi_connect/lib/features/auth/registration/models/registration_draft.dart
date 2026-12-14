import 'dart:io';

/// Immutable draft model holding all registration fields across 8 steps.
/// Uses copyWith() pattern for incremental updates.
/// Mirrors the web SignUpView + `/auth/farmer-signup/` payload shape.
class RegistrationDraft {
  const RegistrationDraft({
    this.currentStep = 1,
    // Step 1: Phone + Password
    this.password,
    // Step 2: OTP Verification
    this.otpVerified = false,
    // Step 3: Personal Details
    this.firstName,
    this.lastName,
    this.gender,
    this.dateOfBirth,
    this.nrcNumber,
    // Step 4: Face ID
    this.faceEmbedding = const [],
    this.faceCaptureMethod,
    // Step 5: Location
    this.phoneNumber,
    this.provinceId,
    this.province,
    this.districtId,
    this.district,
    this.campId,
    this.campExtension,
    this.village,
    this.ward,
    // Step 6: Farm Details
    this.farmingType,
    this.totalLandHectares,
    this.cultivatedHectares,
    this.primaryCrop,
    this.secondaryCrops = const [],
    this.latitude,
    this.longitude,
    // Step 7: Payout
    this.payoutMethod,
    this.email,
    this.mobileMoneyNumber,
    this.bankName,
    this.bankAccountNumber,
    // Step 8: Review
    this.photoFile,
    this.photoUrl,
    this.nrcFrontPhotoFile,
    this.nrcFrontPhotoName,
    this.nrcBackPhotoFile,
    this.nrcBackPhotoName,
    this.nrcFrontImageKey,
    this.nrcBackImageKey,
  });

  final int currentStep;

  // Step 1: Phone + Password
  final String? password;

  // Step 2: OTP Verification
  final bool otpVerified;

  // Step 3: Personal Details
  final String? firstName;
  final String? lastName;
  final String? gender;
  final DateTime? dateOfBirth;
  final String? nrcNumber;

  // Step 4: Face ID
  final List<double> faceEmbedding;
  final String? faceCaptureMethod;

  // Step 5: Location
  final String? phoneNumber;
  final String? provinceId;
  final String? province;
  final String? districtId;
  final String? district;
  final String? campId;
  final String? campExtension;
  final String? village;
  final String? ward;

  // Step 6: Farm Details
  final String? farmingType;
  final String? totalLandHectares;
  final String? cultivatedHectares;
  final String? primaryCrop;
  final List<String> secondaryCrops;
  final double? latitude;
  final double? longitude;

  // Step 7: Payout
  final String? payoutMethod;
  final String? email;
  final String? mobileMoneyNumber;
  final String? bankName;
  final String? bankAccountNumber;

  // Photo (Step 4 Face ID + NRC images)
  final File? photoFile;
  final String? photoUrl;
  final File? nrcFrontPhotoFile;
  final String? nrcFrontPhotoName;
  final File? nrcBackPhotoFile;
  final String? nrcBackPhotoName;
  final String? nrcFrontImageKey;
  final String? nrcBackImageKey;

  RegistrationDraft copyWith({
    int? currentStep,
    String? password,
    bool? otpVerified,
    String? firstName,
    String? lastName,
    String? gender,
    DateTime? dateOfBirth,
    String? nrcNumber,
    List<double>? faceEmbedding,
    String? faceCaptureMethod,
    String? phoneNumber,
    String? provinceId,
    String? province,
    String? districtId,
    String? district,
    String? campId,
    String? campExtension,
    String? village,
    String? ward,
    String? farmingType,
    String? totalLandHectares,
    String? cultivatedHectares,
    String? primaryCrop,
    List<String>? secondaryCrops,
    double? latitude,
    double? longitude,
    String? payoutMethod,
    String? email,
    String? mobileMoneyNumber,
    String? bankName,
    String? bankAccountNumber,
    File? photoFile,
    String? photoUrl,
    File? nrcFrontPhotoFile,
    String? nrcFrontPhotoName,
    File? nrcBackPhotoFile,
    String? nrcBackPhotoName,
    String? nrcFrontImageKey,
    String? nrcBackImageKey,
  }) =>
      RegistrationDraft(
        currentStep: currentStep ?? this.currentStep,
        password: password ?? this.password,
        otpVerified: otpVerified ?? this.otpVerified,
        firstName: firstName ?? this.firstName,
        lastName: lastName ?? this.lastName,
        gender: gender ?? this.gender,
        dateOfBirth: dateOfBirth ?? this.dateOfBirth,
        nrcNumber: nrcNumber ?? this.nrcNumber,
        faceEmbedding: faceEmbedding ?? this.faceEmbedding,
        faceCaptureMethod: faceCaptureMethod ?? this.faceCaptureMethod,
        phoneNumber: phoneNumber ?? this.phoneNumber,
        provinceId: provinceId ?? this.provinceId,
        province: province ?? this.province,
        districtId: districtId ?? this.districtId,
        district: district ?? this.district,
        campId: campId ?? this.campId,
        campExtension: campExtension ?? this.campExtension,
        village: village ?? this.village,
        ward: ward ?? this.ward,
        farmingType: farmingType ?? this.farmingType,
        totalLandHectares: totalLandHectares ?? this.totalLandHectares,
        cultivatedHectares: cultivatedHectares ?? this.cultivatedHectares,
        primaryCrop: primaryCrop ?? this.primaryCrop,
        secondaryCrops: secondaryCrops ?? this.secondaryCrops,
        latitude: latitude ?? this.latitude,
        longitude: longitude ?? this.longitude,
        payoutMethod: payoutMethod ?? this.payoutMethod,
        email: email ?? this.email,
        mobileMoneyNumber: mobileMoneyNumber ?? this.mobileMoneyNumber,
        bankName: bankName ?? this.bankName,
        bankAccountNumber:
            bankAccountNumber ?? this.bankAccountNumber,
        photoFile: photoFile ?? this.photoFile,
        photoUrl: photoUrl ?? this.photoUrl,
        nrcFrontPhotoFile: nrcFrontPhotoFile ?? this.nrcFrontPhotoFile,
        nrcFrontPhotoName: nrcFrontPhotoName ?? this.nrcFrontPhotoName,
        nrcBackPhotoFile: nrcBackPhotoFile ?? this.nrcBackPhotoFile,
        nrcBackPhotoName: nrcBackPhotoName ?? this.nrcBackPhotoName,
        nrcFrontImageKey: nrcFrontImageKey ?? this.nrcFrontImageKey,
        nrcBackImageKey: nrcBackImageKey ?? this.nrcBackImageKey,
      );

  /// Build the POST /auth/farmer-signup/ payload (web-compatible).
  Map<String, dynamic> toSubmissionPayload() {
    final normalized = _withZambiaPrefix(phoneNumber ?? '');
    return {
      'phone_number': normalized,
      if (password != null && password!.isNotEmpty) 'password': password,
      'first_name': firstName ?? '',
      'last_name': lastName ?? '',
      'gender': gender ?? 'O',
      if (dateOfBirth != null)
        'date_of_birth': dateOfBirth!.toIso8601String().split('T').first,
      'nrc_number': nrcNumber ?? '',
      if (provinceId != null && provinceId!.isNotEmpty)
        'province_id': provinceId,
      'province': province ?? '',
      if (districtId != null && districtId!.isNotEmpty)
        'district_id': districtId,
      'district': district ?? '',
      if (campId != null && campId!.isNotEmpty) 'camp_id': campId,
      'camp_extension': campExtension ?? '',
      if (village != null && village!.isNotEmpty) 'village': village,
      if (ward != null && ward!.isNotEmpty) 'ward': ward,
      'farming_type': farmingType ?? 'SUBSISTENCE',
      'total_land_hectares': _toFixed2(totalLandHectares ?? '0'),
      'cultivated_hectares': _toFixed2(cultivatedHectares ?? '0'),
      'primary_crop': primaryCrop ?? '',
      'secondary_crops': secondaryCrops,
      if (email != null && email!.isNotEmpty) 'email': email,
      'payout_method':
          payoutMethod?.isNotEmpty ?? false ? payoutMethod : 'mobile_money',
      if (mobileMoneyNumber != null && mobileMoneyNumber!.isNotEmpty)
        'mobile_money_number': _withZambiaPrefix(mobileMoneyNumber!),
      if (bankName != null && bankName!.isNotEmpty) 'bank_name': bankName,
      if (bankAccountNumber != null && bankAccountNumber!.isNotEmpty)
        'bank_account_number': bankAccountNumber,
      if (latitude != null) 'gps_lat': latitude,
      if (longitude != null) 'gps_lng': longitude,
      if (faceEmbedding.isNotEmpty)
        'biometric_verification': {
          'status': 'SELF_ENROLLED_PENDING_HANDSHAKE',
          'template_source': 'mobile_live_camera',
          'capture_method': faceCaptureMethod ?? 'live_camera',
          'liveness_check': 'camera_stream_capture',
          'face_template': faceEmbedding,
          'face_template_dimensions': faceEmbedding.length,
          'nrc_front_image_uploaded':
              nrcFrontPhotoFile != null,
          if (nrcFrontPhotoName != null)
            'nrc_front_image_name': nrcFrontPhotoName,
          'nrc_back_image_uploaded':
              nrcBackPhotoFile != null,
          if (nrcBackPhotoName != null)
            'nrc_back_image_name': nrcBackPhotoName,
        },
      if (nrcFrontImageKey != null && nrcFrontImageKey!.isNotEmpty)
        'nrc_front_image_key': nrcFrontImageKey,
      if (nrcBackImageKey != null && nrcBackImageKey!.isNotEmpty)
        'nrc_back_image_key': nrcBackImageKey,
    };
  }

  String _toFixed2(String raw) {
    final parsed = double.tryParse(raw);
    if (parsed == null) return raw;
    return parsed.toStringAsFixed(2);
  }

  /// Ensure Zambian phone numbers have a clean +260XXXXXXXXX prefix.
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

  static const RegistrationDraft empty = RegistrationDraft();
}
