import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../config/app_config.dart';
import '../error/app_exception.dart';

/// Run Django first: `python manage.py runserver`
/// Run ngrok: `ngrok http 8000`
/// Copy the URL and pass it as:
/// `flutter run --dart-define=BASE_URL=https://your-url.ngrok-free.app`
///
/// Generic HTTP wrapper for all Farmer app API calls.
///
/// Handles Bearer-token injection, JSON encoding, and response parsing.
class ApiClient {

  ApiClient({String? baseUrl, String? accessToken})
      : _baseUrl = AppConfig.normalizeApiUrl(baseUrl ?? AppConfig.normalizedBaseUrl),
        _accessToken = accessToken,
        _http = http.Client() {
    debugPrint('[ApiClient] Initialized with baseUrl: $_baseUrl');
  }
  static const Duration _requestTimeout = Duration(seconds: 60);

  String _baseUrl;
  String? _accessToken;
  final http.Client _http;

  String get baseUrl => _baseUrl;

  void setBaseUrl(String newBaseUrl) {
    _baseUrl = AppConfig.normalizeApiUrl(newBaseUrl);
    _readCache.clear();
    debugPrint('[ApiClient] Updated baseUrl: $_baseUrl');
  }

  String? get accessToken => _accessToken;

  void setAccessToken(String? token) {
    if (_accessToken != token) _readCache.clear();
    _accessToken = token;
  }

  // ── HTTP primitives ───────────────────────────────────────────────

  /// In-memory GET response cache for offline browsing.
  static final Map<String, Map<String, dynamic>> _readCache = {};

  Future<ApiResponse> get(String path, {Map<String, String>? queryParams}) async {
    final uri = _uri(path, queryParams);
    final cacheKey = uri.toString();
    final cacheable = !path.contains('/deliveries/') && !path.contains('/marketplace/') && !path.contains('/market-prices/');
    int retries = 0;
    while (true) {
      try {
        final response = await _http
            .get(uri, headers: _headers(json: false))
            .timeout(_requestTimeout);
        final decoded = _tryDecode(response.body);
        final result = {
          'statusCode': response.statusCode,
          'data': decoded,
        };
        if (response.statusCode >= 200 && response.statusCode < 300) {
          if (cacheable) _readCache[cacheKey] = result;
          return ApiResponse(response.statusCode, decoded);
        }
        if (response.statusCode == 429) {
          retries++;
          if (retries >= 3) {
            return ApiResponse(response.statusCode, decoded);
          }
          final delay = Duration(seconds: retries * 2);
          debugPrint('[ApiClient] 429 on GET $uri — retrying in ${delay.inSeconds}s ($retries/3)');
          await Future.delayed(delay);
          continue;
        }
        return ApiResponse(response.statusCode, decoded);
      } on Exception catch (e, st) {
        debugPrint('[ApiClient] GET $uri failed: $e');
        if (cacheable && _readCache.containsKey(cacheKey)) {
          final cached = _readCache[cacheKey]!;
          if (cached['data'] != null) {
            return ApiResponse(200, cached['data']);
          }
        }
        throw ErrorHandler.mapException(e, st);
      }
    }
  }

  Future<ApiResponse> post(String path, {Object? body}) async {
    final uri = _uri(path);
    int retries = 0;
    while (true) {
      try {
        final response = await _http
            .post(uri, headers: _headers(), body: body != null ? jsonEncode(body) : null)
            .timeout(_requestTimeout);
        if (response.statusCode == 429) {
          retries++;
          if (retries >= 3) return ApiResponse(response.statusCode, _tryDecode(response.body));
          await Future.delayed(Duration(seconds: retries * 2));
          continue;
        }
        return ApiResponse(response.statusCode, _tryDecode(response.body));
      } on Exception catch (e, st) {
        debugPrint('[ApiClient] POST $uri failed: $e');
        throw ErrorHandler.mapException(e, st);
      }
    }
  }

  Future<ApiResponse> uploadImage(String path, {required String filePath, required Map<String, String> fields}) async {
    final request = http.MultipartRequest('POST', _uri(path));
    request.headers.addAll(_headers(json: false));
    request.fields.addAll(fields);
    request.files.add(await http.MultipartFile.fromPath('file', filePath));
    final response = await http.Response.fromStream(await _http.send(request).timeout(_requestTimeout));
    return ApiResponse(response.statusCode, _tryDecode(response.body));
  }

  Future<ApiResponse> patch(String path, {Object? body}) async {
    final uri = _uri(path);
    int retries = 0;
    while (true) {
      try {
        final response = await _http
            .patch(uri, headers: _headers(), body: body != null ? jsonEncode(body) : null)
            .timeout(_requestTimeout);
        if (response.statusCode == 429) {
          retries++;
          if (retries >= 3) return ApiResponse(response.statusCode, _tryDecode(response.body));
          await Future.delayed(Duration(seconds: retries * 2));
          continue;
        }
        return ApiResponse(response.statusCode, _tryDecode(response.body));
      } on Exception catch (e, st) {
        debugPrint('[ApiClient] PATCH $uri failed: $e');
        throw ErrorHandler.mapException(e, st);
      }
    }
  }

  Future<http.Response> getRaw(String path) async {
    final uri = _uri(path);
    try {
      return await _http
          .get(uri, headers: _headers(json: false))
          .timeout(_requestTimeout);
    } on Exception catch (e, st) {
      debugPrint('[ApiClient] GET $uri failed: $e');
      throw ErrorHandler.mapException(e, st);
    }
  }

  // ── Internals ─────────────────────────────────────────────────────

  Uri _uri(String path, [Map<String, String>? queryParams]) {
    final base = Uri.parse('$baseUrl${_resolvePath(path)}');
    if (queryParams != null && queryParams.isNotEmpty) {
      return base.replace(queryParameters: {
        ...base.queryParameters,
        ...queryParams,
      },);
    }
    return base;
  }

  String _resolvePath(String path) {
    if (baseUrl.contains('/api/v1') && path.startsWith('/api/v1/')) {
      return path.substring('/api/v1'.length);
    }
    return path;
  }

  Map<String, String> _headers({bool json = true}) {
    final h = <String, String>{};
    if (json) h['Content-Type'] = 'application/json';
    // Only add ngrok header when actually using an ngrok tunnel
    if (baseUrl.contains('ngrok')) {
      h['ngrok-skip-browser-warning'] = 'true';
    }
    final token = _accessToken?.trim();
    if (token != null && token.isNotEmpty) {
      h['Authorization'] = 'Bearer $token';
    }
    return h;
  }

  dynamic _tryDecode(String body) {
    if (body.isEmpty) return null;
    try {
      return jsonDecode(body);
    } on Exception catch (e) {
      debugPrint('[ApiClient] JSON decode error: $e');
      return body;
    }
  }
}

/// Thin wrapper around a parsed API response.
class ApiResponse {
  const ApiResponse(this.statusCode, this.data);
  final int statusCode;
  final dynamic data;

  bool get ok => statusCode >= 200 && statusCode < 300;

  Map<String, dynamic> get map =>
      data is Map<String, dynamic> ? data as Map<String, dynamic> : {};

  List<dynamic> get list => data is List ? data as List : [];
}
