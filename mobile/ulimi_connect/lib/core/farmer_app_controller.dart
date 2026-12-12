import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:path_provider/path_provider.dart';

import 'api_client.dart';
import 'api_config.dart';
import 'api_url_service.dart';
import 'network/sync_service.dart';
import 'secure_local_store.dart';
import 'storage/offline_queue.dart';

/// Central app-level state for the Farmer app.
///
/// Manages auth session, farmer profile, and data fetching.
class FarmerAppController extends ChangeNotifier {
  FarmerAppController({
    ApiClient? apiClient,
    SecureLocalStore? localStore,
  })  : api = apiClient ??
            ApiClient(
              baseUrl: ApiConfig.baseUrl,
              accessToken: ApiConfig.seedToken.isNotEmpty
                  ? ApiConfig.seedToken
                  : null,
            ),
        _store = localStore ?? SecureLocalStore();

  final ApiClient api;
  final SecureLocalStore _store;

  OfflineQueue? _offlineQueue;
  SyncService? _syncService;

  OfflineQueue? get offlineQueue => _offlineQueue;
  SyncService? get syncService => _syncService;
  int get pendingSyncCount => _syncService?.pendingCount ?? 0;

  bool _initialized = false;
  bool get initialized => _initialized;

  // ── Auth state ──────────────────────────────────────────────────

  String? _accessToken;
  String? _refreshToken;
  /// Human-readable farmer display code. For display only.
  String? _farmerId;
  /// Raw UUID — used in API URL paths like /farmers/<uuid>/qr-code/.
  String? _farmerUuid;
  Map<String, dynamic>? _user;

  bool _mustChangePassword = false;

  String? get accessToken => _accessToken;
  /// The human-readable farmer display code.
  String? get farmerId => _farmerId;
  /// The raw UUID for internal API calls.
  String? get farmerUuid => _farmerUuid;
  Map<String, dynamic>? get user => _user;
  bool get mustChangePassword => _mustChangePassword;
  bool get hasSession =>
      _accessToken != null && _accessToken!.trim().isNotEmpty;

  // ── Profile cache ─────────────────────────────────────────────

  Map<String, dynamic>? _profile;
  Map<String, dynamic>? get profile => _profile;

  bool get isApproved {
    final status = _profile?['verification_status']?.toString().toUpperCase() ?? '';
    return status == 'VERIFIED' || status == 'APPROVED';
  }

  bool _profileLoading = false;
  bool get profileLoading => _profileLoading;

  // ── Initialisation ─────────────────────────────────────────────

  Future<void> initialize() async {
    // Migrate legacy plaintext session to secure storage on first run.
    await _store.migrateFromLegacyStore();

    final session = await _store.loadSession();
    if (session != null) {
      _accessToken = session['access']?.toString();
      _refreshToken = session['refresh']?.toString();
      // farmer_id = friendly display code; farmer_uuid = raw UUID for API routes.
      _farmerId = session['farmer_id']?.toString();
      _farmerUuid = session['farmer_uuid']?.toString();
      final u = session['user'];
      if (u is Map<String, dynamic>) {
        _user = u.map(MapEntry.new);
      }
      // Clear expired session on app start
      if (_accessToken != null && _isAccessTokenExpired()) {
        debugPrint('[UlimiConnect] Stored session expired — clearing');
        await _store.clearSession();
        _accessToken = null;
        _refreshToken = null;
        _farmerId = null;
        _farmerUuid = null;
        _user = null;
      } else if (_accessToken != null) {
        _startSessionMonitor();
      }
      api.setAccessToken(_accessToken);
    }
    if (_farmerId == null && ApiConfig.seedFarmerId.isNotEmpty) {
      _farmerId = ApiConfig.seedFarmerId;
    }
    _profile = await _store.loadProfile();
    _initialized = true;

    // ── Offline queue + sync ──────────────────────────────────────
    try {
      final appDir = await getApplicationDocumentsDirectory();
      _offlineQueue = await OfflineQueue.open(appDir.path);
      _syncService = SyncService(
        apiClient: api,
        offlineQueue: _offlineQueue!,
      );
      await _syncService!.startAutoSync();
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] Failed to init offline queue: $e');
    }

    notifyListeners();
  }

  // ── OTP Auth ──────────────────────────────────────────────────

  bool _otpLoading = false;
  bool get otpLoading => _otpLoading;
  String? _lastAuthError;
  String? get lastAuthError => _lastAuthError;

  String? _extractErrorMessage(ApiResponse res) {
    final body = res.map;
    final detail = body['detail']?.toString();
    if (detail != null && detail.isNotEmpty) {
      return detail;
    }
    final error = body['error'];
    if (error is Map && error['message'] != null) {
      final message = error['message'].toString();
      if (message.isNotEmpty) {
        return message;
      }
    }
    return null;
  }

  Future<bool> requestOtp({
    required String identifier,
    required String password,
  }) async {
    _otpLoading = true;
    _lastAuthError = null;
    notifyListeners();
    try {
      final res = await api.post('/api/v1/auth/otp/request/', body: {
        'identifier': _normalizeIdentifier(identifier),
        'password': password,
      },);
      if (!res.ok) {
        _lastAuthError = _extractErrorMessage(res) ?? 'Could not send OTP.';
      }
      return res.ok;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] OTP request failed: $e');
      _lastAuthError = 'Could not send OTP.';
      if (e is SocketException) {
        debugPrint('[UlimiConnect] Cannot reach backend at ${api.baseUrl}. Is the server running?');
      }
      return false;
    } finally {
      _otpLoading = false;
      notifyListeners();
    }
  }

  Future<bool> verifyOtp({
    required String identifier,
    required String otp,
  }) async {
    _otpLoading = true;
    _lastAuthError = null;
    notifyListeners();
    try {
      final normalizedOtp = otp.replaceAll(RegExp(r'\s+'), '');
      if (normalizedOtp.length != 6) return false;

      final res = await api.post('/api/v1/auth/otp/verify/', body: {
        'identifier': _normalizeIdentifier(identifier),
        'otp': normalizedOtp,
      },);
      if (!res.ok) {
        _lastAuthError = _extractErrorMessage(res) ?? 'Sign-in failed.';
        return false;
      }
      final body = res.map;
      _accessToken = body['access']?.toString();
      _refreshToken = body['refresh']?.toString();
      final u = body['user'];
      if (u is Map<String, dynamic>) {
        _user = u.map(MapEntry.new);
      }
      // Extract farmer_id (display code) and farmer_uuid (raw UUID) from JWT.
      _farmerId = _extractClaimFromJwt(_accessToken, 'farmer_id')
          ?? _user?['id']?.toString();
      _farmerUuid = _extractClaimFromJwt(_accessToken, 'farmer_uuid')
          ?? _farmerId;
      api.setAccessToken(_accessToken);

      // Check if the user must change their temporary password.
      final needsPwChange =
          body['must_change_password'] == true ||
          (body['user'] is Map && (body['user'] as Map)['must_change_password'] == true);
      if (needsPwChange) {
        _mustChangePassword = true;
        // Do NOT persist the session yet — the user still needs to
        // change their password before we consider them fully signed in.
        return true;
      }

      _mustChangePassword = false;
      await _persistSession();
      _startSessionMonitor();
      return true;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] OTP verify failed: $e');
      _lastAuthError = 'Sign-in failed.';
      if (e is SocketException) {
        debugPrint('[UlimiConnect] Cannot reach backend at ${api.baseUrl}. Is the server running?');
      }
      return false;
    } finally {
      _otpLoading = false;
      notifyListeners();
    }
  }

  /// Change the user's password.  Returns `null` on success (tokens are
  /// refreshed in-place) or an error message string on failure.
  Future<String?> changePassword({
    required String oldPassword,
    required String newPassword,
    required String confirmPassword,
  }) async {
    try {
      final res = await api.post('/api/v1/auth/change-password/', body: {
        'old_password': oldPassword,
        'new_password': newPassword,
        'confirm_password': confirmPassword,
      },);
      if (!res.ok) {
        return _extractErrorMessage(res) ?? 'Could not change password.';
      }
      // The backend returns fresh tokens after a successful password change.
      final body = res.map;
      final data = body['data'] is Map<String, dynamic>
          ? (body['data'] as Map<String, dynamic>).map(MapEntry.new)
          : body;
      _accessToken = data['access']?.toString() ?? _accessToken;
      _refreshToken = data['refresh']?.toString() ?? _refreshToken;
      final u = data['user'];
      if (u is Map<String, dynamic>) {
        _user = u.map(MapEntry.new);
      }
      api.setAccessToken(_accessToken);
      _mustChangePassword = false;
      await _persistSession();
      _startSessionMonitor();
      notifyListeners();
      return null; // success
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] changePassword failed: $e');
      return 'Could not change password. Please try again.';
    }
  }

  // ── Password Reset ──────────────────────────────────────────

  /// Request a password-reset OTP.  Returns `null` on success or an error
  /// message on failure.
  Future<String?> requestPasswordReset(String identifier) async {
    _lastAuthError = null;
    try {
      final res = await api.post(
        '/api/v1/auth/password-reset/request/',
        body: {'identifier': _normalizeIdentifier(identifier)},
      );
      if (!res.ok) {
        return _extractErrorMessage(res) ?? 'Could not send reset code.';
      }
      return null;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] requestPasswordReset failed: $e');
      return 'Could not send reset code. Please try again.';
    }
  }

  /// Verify the password-reset OTP and return a one-time `reset_token`.
  /// Returns `null` on failure (check [lastAuthError]).
  Future<String?> verifyPasswordResetOtp(
    String identifier,
    String otp,
  ) async {
    _lastAuthError = null;
    try {
      final res = await api.post(
        '/api/v1/auth/password-reset/verify/',
        body: {
          'identifier': _normalizeIdentifier(identifier),
          'otp': otp.replaceAll(RegExp(r'\s+'), ''),
        },
      );
      if (!res.ok) {
        _lastAuthError =
            _extractErrorMessage(res) ?? 'Invalid reset code.';
        return null;
      }
      final body = res.map;
      return body['reset_token']?.toString() ??
          body['token']?.toString();
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] verifyPasswordResetOtp failed: $e');
      _lastAuthError = 'Could not verify reset code.';
      return null;
    }
  }

  /// Complete the password reset with a new password.  Auto-logs in on
  /// success.  Returns `null` on success or an error message on failure.
  Future<String?> confirmPasswordReset(
    String identifier,
    String resetToken,
    String newPassword,
    String confirmPassword,
  ) async {
    try {
      final res = await api.post(
        '/api/v1/auth/password-reset/confirm/',
        body: {
          'identifier': _normalizeIdentifier(identifier),
          'reset_token': resetToken,
          'new_password': newPassword,
          'confirm_password': confirmPassword,
        },
      );
      if (!res.ok) {
        return _extractErrorMessage(res) ?? 'Could not reset password.';
      }
      final body = res.map;
      _accessToken = body['access']?.toString();
      _refreshToken = body['refresh']?.toString();
      final u = body['user'];
      if (u is Map<String, dynamic>) {
        _user = u.map(MapEntry.new);
      }
      api.setAccessToken(_accessToken);
      _mustChangePassword = false;
      await _persistSession();
      _startSessionMonitor();
      return null;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] confirmPasswordReset failed: $e');
      return 'Could not reset password. Please try again.';
    }
  }

  Future<void> signOut() async {
    _stopSessionMonitor();
    _syncService?.stopAutoSync();
    try {
      if (_refreshToken != null) {
        await api.post('/api/v1/auth/logout/',
            body: {'refresh': _refreshToken},);
      }
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] signOut: logout request failed: $e');
    }
    _accessToken = null;
    _refreshToken = null;
    _farmerId = null;
    _farmerUuid = null;
    _user = null;
    _profile = null;
    _mustChangePassword = false;
    api.setAccessToken(null);
    await _store.clearSession();
    await _store.clearProfile();
    notifyListeners();
  }

  // ── Farmer profile ────────────────────────────────────────────

  String? _profileError;
  String? get profileError => _profileError;

  Future<void> loadProfile() async {
    if (_farmerId == null) {
      debugPrint('[UlimiConnect] loadProfile: No farmer ID — skipping API call');
      _profileError = 'Not signed in';
      _profileLoading = false;
      notifyListeners();
      return;
    }
    if (_profileLoading) {
      debugPrint('[UlimiConnect] loadProfile: Already loading — skipping duplicate call');
      return;
    }
    _profileLoading = true;
    _profileError = null;
    notifyListeners();
    try {
      debugPrint('[UlimiConnect] loadProfile: Fetching profile from API...');
      final res = await api.get('/api/v1/farmers/me/profile/');
      debugPrint('[UlimiConnect] loadProfile: Response status=${res.statusCode}, ok=${res.ok}');
      
      if (res.ok && res.data is Map<String, dynamic>) {
        _profile = _normalizeProfilePayload(res.map);
        debugPrint('[UlimiConnect] loadProfile: Profile loaded — ${_profile!['first_name']} ${_profile!['last_name']}');
        await _store.saveProfile(_profile!);
      } else {
        debugPrint('[UlimiConnect] loadProfile: Response not OK (${res.statusCode})');
        // Fallback to cached profile if available
        _profile ??= await _store.loadProfile();
        _profileError = 'Could not load profile from server';
      }
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] loadProfile: Error: $e');
      // Fallback to cached profile if available
      _profile ??= await _store.loadProfile();
      _profileError = 'Could not connect to server';
    } finally {
      _profileLoading = false;
      notifyListeners();
    }
  }

  Map<String, dynamic> _normalizeProfilePayload(Map<String, dynamic> raw) {
    if (raw['farmer'] is! Map) {
      return raw;
    }

    final farmer = (raw['farmer'] as Map)
        .map((k, v) => MapEntry(k.toString(), v));
    final account = raw['account'] is Map
        ? (raw['account'] as Map).map((k, v) => MapEntry(k.toString(), v))
        : <String, dynamic>{};
    final kyc = raw['kyc'] is Map
        ? (raw['kyc'] as Map).map((k, v) => MapEntry(k.toString(), v))
        : <String, dynamic>{};
    final score = raw['activity'] is Map && (raw['activity'] as Map)['score'] is Map
        ? (((raw['activity'] as Map)['score']) as Map)
            .map((k, v) => MapEntry(k.toString(), v))
        : <String, dynamic>{};

    final fullName = farmer['fullName']?.toString().trim() ?? '';
    final nameParts = fullName.split(RegExp(r'\s+')).where((part) => part.isNotEmpty).toList();
    final firstName = farmer['firstName']?.toString().trim().isNotEmpty ?? false
        ? farmer['firstName']?.toString().trim()
        : (nameParts.isNotEmpty ? nameParts.first : '');
    final lastName = nameParts.length > 1
        ? nameParts.sublist(1).join(' ')
        : '';

    final verificationStatus = (kyc['status']?.toString().toLowerCase() == 'approved' ||
            (farmer['verifiedLabel']?.toString().toLowerCase().contains('verified') ?? false))
        ? 'VERIFIED'
        : 'PENDING';

    return {
      ...raw,
      ...farmer,
      'id': farmer['id']?.toString() ?? _farmerUuid ?? _farmerId,
      // farmer_id from FarmerDetailSerializer is already the display code.
      'farmerId': farmer['farmer_id']?.toString() ?? farmer['farmerId']?.toString() ?? _farmerId,
      'farmer_id_display': farmer['farmer_id']?.toString() ?? farmer['farmerId']?.toString() ?? _farmerId,
      'reference': farmer['farmer_id']?.toString() ?? farmer['farmerId']?.toString() ?? _farmerId,
      'first_name': firstName ?? '',
      'firstName': firstName ?? '',
      'last_name': lastName,
      'full_name': fullName,
      'nrc_number': farmer['nrc']?.toString() ?? '',
      'nrc': farmer['nrc']?.toString() ?? '',
      'phone_number': _user?['phone_number']?.toString() ?? '',
      'camp_extension': farmer['camp']?.toString() ?? '',
      'camp': farmer['camp']?.toString() ?? '',
      'district': farmer['district']?.toString() ?? '',
      'province': farmer['province']?.toString() ?? '',
      'primary_crop': farmer['primaryCrop']?.toString() ?? '—',
      'verification_status': verificationStatus,
      'verifiedLabel': farmer['verifiedLabel']?.toString() ?? '',
      'wallet_provider': account['walletProvider']?.toString() ?? '',
      'member_since': account['memberSince']?.toString() ?? '',
      'verification_date': account['verificationDate']?.toString() ?? '',
      'farmerscore_band': score['band']?.toString() ?? '',
      'farmerscore_value': score['value'],
    };
  }

  // ── Dashboard ─────────────────────────────────────────────────

  Future<Map<String, dynamic>?> loadDashboard() async {
    try {
      final res = await api.get('/api/v1/farmers/me/dashboard/');
      if (res.ok) return res.map;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] loadDashboard failed: $e');
    }
    return null;
  }

  // ── Payments ──────────────────────────────────────────────────

  Future<List<Map<String, dynamic>>> fetchPayments() async {
    try {
      final res = await api.get('/api/v1/farmers/me/payments/');
      if (res.ok) {
        final data = res.data;
        if (data is List) {
          return data.whereType<Map<String, dynamic>>().map((m) =>
              m.map(MapEntry.new),).toList();
        }
        if (data is Map && data['results'] is List) {
          return (data['results'] as List).whereType<Map<String, dynamic>>().map((m) =>
              m.map(MapEntry.new),).toList();
        }
      }
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] fetchPayments failed: $e');
    }
    return [];
  }

  // ── Market prices ─────────────────────────────────────────────

  Future<List<Map<String, dynamic>>> fetchMarketPrices() async {
    try {
      final res = await api.get('/api/v1/farmers/me/market-prices/');
      if (res.ok) {
        final data = res.data;
        if (data is List) {
          return data.whereType<Map<String, dynamic>>().map((m) =>
              m.map(MapEntry.new),).toList();
        }
        if (data is Map) {
          final exchange = data['exchange_prices'];
          final local = data['results'];
          return [
            if (exchange is List)
              ...exchange.whereType<Map<String, dynamic>>(),
            if (local is List)
              ...local.whereType<Map<String, dynamic>>().where(
                    (row) => row['open_market_price'] != 0,
                  ),
          ];
        }
      }
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] fetchMarketPrices failed: $e');
    }
    return [];
  }

  // ── Notifications ─────────────────────────────────────────────

  Future<List<Map<String, dynamic>>> fetchNotifications() async {
    try {
      final res = await api.get('/api/v1/notifications/logs/');
      if (res.ok) {
        final data = res.data;
        if (data is List) {
          return data.whereType<Map<String, dynamic>>().map((m) =>
              m.map(MapEntry.new),).toList();
        }
        if (data is Map && data['results'] is List) {
          return (data['results'] as List).whereType<Map<String, dynamic>>().map((m) =>
              m.map(MapEntry.new),).toList();
        }
      }
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] fetchNotifications failed: $e');
    }
    return [];
  }

  // ── Cooperative ────────────────────────────────────────────────

  Future<Map<String, dynamic>?> fetchCooperativeData() async {
    try {
      final res = await api.get('/api/v1/farmers/me/cooperative/');
      if (res.ok && res.data is Map<String, dynamic>) return res.map;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] fetchCooperativeData failed: $e');
    }
    return null;
  }

  Future<Map<String, dynamic>?> fetchGroupPaymentReport() async {
    try {
      final res = await api.get('/api/v1/farmers/me/cooperative/payment-report/');
      if (res.ok && res.data is Map<String, dynamic>) return res.map;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] fetchGroupPaymentReport failed: $e');
    }
    return null;
  }

  // ── Credit Score ────────────────────────────────────────────────

  Future<Map<String, dynamic>?> fetchCreditScore() async {
    try {
      final res = await api.get('/api/v1/analytics/credit-scores/latest/');
      if (res.ok && res.data is Map<String, dynamic>) return res.map;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] fetchCreditScore failed: $e');
    }
    return null;
  }

  // ── Blockchain Verification ──────────────────────────────────

  Future<Map<String, dynamic>?> verifyBlockchain(String txHash) async {
    try {
      final res = await api.get('/api/v1/blockchain/blocks/verify/',
          queryParams: {'tx_hash': txHash},);
      return res.map;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] verifyBlockchain failed: $e');
    }
    return null;
  }

  // ── QR Code ───────────────────────────────────────────────────

  Future<List<int>?> fetchQrCodeBytes() async {
    // Use the UUID for the URL path, not the display code.
    final id = _farmerUuid ?? _farmerId;
    if (id == null) return null;
    try {
      final response = await api.getRaw('/api/v1/farmers/$id/qr-code/');
      if (response.statusCode == 200) {
        return response.bodyBytes.toList();
      }
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] fetchQrCodeBytes failed: $e');
    }
    return null;
  }

  // ── Nominees ──────────────────────────────────────────────────

  Future<List<Map<String, dynamic>>> _parseListResponse(ApiResponse res) async {
    if (res.ok) {
      final data = res.data;
      if (data is List) {
        return data.whereType<Map<String, dynamic>>().map((m) => m.map(MapEntry.new)).toList();
      }
      if (data is Map && data['results'] is List) {
        return (data['results'] as List).whereType<Map<String, dynamic>>().map((m) => m.map(MapEntry.new)).toList();
      }
    }
    return [];
  }

  Map<String, dynamic>? _parseSingleResponse(ApiResponse res) {
    if (res.ok && res.data is Map<String, dynamic>) return res.map;
    return null;
  }

  Future<List<Map<String, dynamic>>> listNominees({String? status}) async {
    final params = <String, String>{};
    if (status != null) params['status'] = status;
    try {
      final res = await api.get('/api/v1/nominees/', queryParams: params);
      return _parseListResponse(res);
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] listNominees failed: $e');
      rethrow;
    }
  }

  Future<Map<String, dynamic>?> createNominee(Map<String, dynamic> body) async {
    final ok = await tryOrQueue(
      kind: 'nominee_create',
      path: '/api/v1/nominees/',
      body: body,
    );
    if (!ok) {
      throw Exception('Could not create nominee — please check your details.');
    }
    return null; // queued or succeeded
  }

  Future<Map<String, dynamic>?> updateNominee(String id, Map<String, dynamic> body) async {
    final ok = await tryOrQueue(
      kind: 'nominee_update',
      path: '/api/v1/nominees/$id/',
      body: body,
      method: 'PATCH',
    );
    if (!ok) {
      throw Exception('Could not update nominee.');
    }
    return null;
  }

  Future<void> authorizeNominee(String id) async {
    final ok = await tryOrQueue(
      kind: 'nominee_authorize',
      path: '/api/v1/nominees/$id/record-farmer-authorization/',
      body: {},
    );
    if (!ok) {
      throw Exception('Could not authorize nominee.');
    }
  }

  Future<void> activateNominee(String id) async {
    final ok = await tryOrQueue(
      kind: 'nominee_activate',
      path: '/api/v1/nominees/$id/activate/',
      body: {},
    );
    if (!ok) {
      throw Exception('Could not activate nominee.');
    }
  }

  Future<void> revokeNominee(String id) async {
    final ok = await tryOrQueue(
      kind: 'nominee_revoke',
      path: '/api/v1/nominees/$id/revoke/',
      body: {},
    );
    if (!ok) {
      throw Exception('Could not revoke nominee.');
    }
  }

  String? _extractApiError(ApiResponse res) {
    final body = res.map;
    final detail = body['detail']?.toString();
    if (detail != null && detail.isNotEmpty) return detail;
    final keys = body.keys.where((k) => k != 'detail').toList();
    if (keys.isNotEmpty) {
      final first = body[keys.first];
      if (first is List && first.isNotEmpty) return first.first.toString();
      if (first is String && first.isNotEmpty) return first;
    }
    return null;
  }

  // ── Offline mutation helpers ────────────────────────────────

  /// Attempt an API call first; on network failure, queue for later sync.
  /// Returns `true` if the call succeeded or was queued, `false` on
  /// non-retryable error.
  Future<bool> tryOrQueue({
    required String kind,
    required String path,
    required Map<String, dynamic> body,
    String method = 'POST',
  }) async {
    try {
      final res = method.toUpperCase() == 'PATCH'
          ? await api.patch(path, body: body)
          : await api.post(path, body: body);
      if (res.ok) return true;
      // 4xx errors are probably bad data — don't retry offline
      if (res.statusCode >= 400 && res.statusCode < 500) return false;
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] tryOrQueue fallback to queue: $e');
    }
    // Queue for later
    if (_syncService != null && _offlineQueue != null) {
      await _syncService!.enqueue(kind, path, body, method: method);
      notifyListeners();
    }
    return true; // queued — operation considered saved
  }

  // ── Session expiry monitor ────────────────────────────────────

  Timer? _sessionMonitorTimer;

  bool _isAccessTokenExpired() {
    final expStr = _extractClaimFromJwt(_accessToken, 'exp');
    if (expStr == null) return true;
    final exp = int.tryParse(expStr);
    if (exp == null) return true;
    return DateTime.now().millisecondsSinceEpoch >= exp * 1000;
  }

  void _startSessionMonitor() {
    _stopSessionMonitor();
    _sessionMonitorTimer = Timer.periodic(
      const Duration(minutes: 1),
      (_) {
        if (hasSession && _isAccessTokenExpired()) {
          debugPrint('[UlimiConnect] Session token expired — signing out');
          signOut();
        }
      },
    );
  }

  void _stopSessionMonitor() {
    _sessionMonitorTimer?.cancel();
    _sessionMonitorTimer = null;
  }

  // ── Helpers ───────────────────────────────────────────────────

  /// Decode a single claim from a JWT access token without verification.
  String? _extractClaimFromJwt(String? token, String claim) {
    if (token == null || token.isEmpty) return null;
    try {
      final parts = token.split('.');
      if (parts.length != 3) return null;
      final payload = parts[1];
      final normalized = base64Url.normalize(payload);
      final decoded = utf8.decode(base64Url.decode(normalized));
      final map = jsonDecode(decoded);
      if (map is Map && map[claim] != null) {
        final value = map[claim].toString();
        return value.isNotEmpty && value != 'null' ? value : null;
      }
    } on Exception catch (e) {
      debugPrint('[UlimiConnect] _extractClaimFromJwt failed: $e');
    }
    return null;
  }

  String _normalizePhone(String value) {
    final trimmed = value.trim().replaceAll(RegExp(r'\s+'), '');
    if (trimmed.startsWith('0')) return '+260${trimmed.substring(1)}';
    if (trimmed.startsWith('260')) return '+$trimmed';
    return trimmed.startsWith('+') ? trimmed : '+$trimmed';
  }

  String _normalizeNrc(String value) => value.trim().replaceAll(RegExp(r'\s+'), '').toUpperCase();

  String _normalizeIdentifier(String value) {
    final trimmed = value.trim();
    if (trimmed.contains('@')) {
      return trimmed.toLowerCase();
    }
    if (RegExp(r'^\d{6}\/\d{2}\/\d$').hasMatch(_normalizeNrc(trimmed))) {
      return _normalizeNrc(trimmed);
    }
    return _normalizePhone(trimmed);
  }

  String get currentApiBaseUrl => api.baseUrl;

  Future<String> updateApiBaseUrl(String url) async {
    final normalized = await ApiUrlService.setApiUrl(url);
    api.setBaseUrl(normalized);
    notifyListeners();
    return normalized;
  }

  Future<String> resetApiBaseUrl() async {
    await ApiUrlService.resetToDefault();
    final fallback = ApiUrlService.getDefaultUrl();
    api.setBaseUrl(fallback);
    notifyListeners();
    return fallback;
  }

  Future<void> _persistSession() async {
    await _store.saveSession({
      'access': _accessToken,
      'refresh': _refreshToken,
      'farmer_id': _farmerId,
      'farmer_uuid': _farmerUuid,
      'user': _user,
    });
  }
}
