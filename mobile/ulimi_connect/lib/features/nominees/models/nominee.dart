/// Data model for the [FarmerNominee] API resource.
class Nominee {

  const Nominee({
    required this.id,
    required this.fullName,
    required this.nrcNumber,
    required this.phoneNumber,
    this.relationship,
    this.notes,
    required this.canDeliverCrop,
    required this.canReceivePayment,
    required this.status,
    this.farmerName,
    this.farmerNrc,
    this.userEmail,
    this.registeredByName,
    this.farmerAuthorizedByName,
    this.nomineeTermsAcceptedByName,
    this.seasonCode,
    this.permissionSummary = const [],
    this.consentStatus = 'pending',
    this.temporaryPassword,
    this.farmerAuthorizedAt,
    this.nomineeTermsAcceptedAt,
    this.termsVersion,
    this.termsAcceptanceMethod,
    this.identityVerifiedAt,
  });

  factory Nominee.fromJson(Map<String, dynamic> json) {
    return Nominee(
      id: json['id']?.toString() ?? '',
      fullName: json['full_name']?.toString() ?? '',
      nrcNumber: json['nrc_number']?.toString() ?? '',
      phoneNumber: json['phone_number']?.toString() ?? '',
      relationship: json['relationship']?.toString(),
      notes: json['notes']?.toString(),
      canDeliverCrop: json['can_deliver_crop'] == true,
      canReceivePayment: json['can_receive_payment'] == true,
      status: json['status']?.toString() ?? 'PENDING_VERIFICATION',
      farmerName: json['farmer_name']?.toString(),
      farmerNrc: json['farmer_nrc']?.toString(),
      userEmail: json['user_email']?.toString(),
      registeredByName: json['registered_by_name']?.toString(),
      farmerAuthorizedByName: json['farmer_authorized_by_name']?.toString(),
      nomineeTermsAcceptedByName:
          json['nominee_terms_accepted_by_name']?.toString(),
      seasonCode: json['season_code']?.toString(),
      permissionSummary: (json['permission_summary'] is List)
          ? (json['permission_summary'] as List)
              .map((e) => e.toString())
              .toList()
          : [],
      consentStatus: json['consent_status']?.toString() ?? 'pending',
      temporaryPassword: json['temporary_password']?.toString(),
      farmerAuthorizedAt: json['farmer_authorized_at']?.toString(),
      nomineeTermsAcceptedAt: json['nominee_terms_accepted_at']?.toString(),
      termsVersion: json['terms_version']?.toString(),
      termsAcceptanceMethod: json['terms_acceptance_method']?.toString(),
      identityVerifiedAt: json['identity_verified_at']?.toString(),
    );
  }
  final String id;
  final String fullName;
  final String nrcNumber;
  final String phoneNumber;
  final String? relationship;
  final String? notes;
  final bool canDeliverCrop;
  final bool canReceivePayment;
  final String status;
  final String? farmerName;
  final String? farmerNrc;
  final String? userEmail;
  final String? registeredByName;
  final String? farmerAuthorizedByName;
  final String? nomineeTermsAcceptedByName;
  final String? seasonCode;
  final List<String> permissionSummary;
  final String consentStatus;
  final String? temporaryPassword;
  final String? farmerAuthorizedAt;
  final String? nomineeTermsAcceptedAt;
  final String? termsVersion;
  final String? termsAcceptanceMethod;
  final String? identityVerifiedAt;

  Map<String, dynamic> toCreateUpdateJson() => {
      'full_name': fullName,
      'nrc_number': nrcNumber,
      'phone_number': phoneNumber,
      if (relationship != null && relationship!.isNotEmpty)
        'relationship': relationship,
      if (notes != null && notes!.isNotEmpty) 'notes': notes,
      'can_deliver_crop': canDeliverCrop,
      'can_receive_payment': canReceivePayment,
    };

  Nominee copyWith({
    String? id,
    String? fullName,
    String? nrcNumber,
    String? phoneNumber,
    String? relationship,
    String? notes,
    bool? canDeliverCrop,
    bool? canReceivePayment,
    String? status,
    String? consentStatus,
  }) => Nominee(
      id: id ?? this.id,
      fullName: fullName ?? this.fullName,
      nrcNumber: nrcNumber ?? this.nrcNumber,
      phoneNumber: phoneNumber ?? this.phoneNumber,
      relationship: relationship ?? this.relationship,
      notes: notes ?? this.notes,
      canDeliverCrop: canDeliverCrop ?? this.canDeliverCrop,
      canReceivePayment: canReceivePayment ?? this.canReceivePayment,
      status: status ?? this.status,
      consentStatus: consentStatus ?? this.consentStatus,
      farmerName: farmerName,
      farmerNrc: farmerNrc,
      userEmail: userEmail,
      registeredByName: registeredByName,
      farmerAuthorizedByName: farmerAuthorizedByName,
      nomineeTermsAcceptedByName: nomineeTermsAcceptedByName,
      seasonCode: seasonCode,
      permissionSummary: permissionSummary,
      temporaryPassword: temporaryPassword,
      farmerAuthorizedAt: farmerAuthorizedAt,
      nomineeTermsAcceptedAt: nomineeTermsAcceptedAt,
      termsVersion: termsVersion,
      termsAcceptanceMethod: termsAcceptanceMethod,
      identityVerifiedAt: identityVerifiedAt,
    );
}
