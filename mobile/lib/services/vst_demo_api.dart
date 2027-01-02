import 'dart:convert';

import 'package:http/http.dart' as http;

/// Client for the isolated BingX VST demo API. No BingX exchange secret is
/// accepted here; exchange credentials remain on the backend.
class VstDemoApi {
  VstDemoApi({http.Client? client}) : _client = client ?? http.Client();

  final http.Client _client;

  Uri _uri(String baseUrl, String path) {
    final base = baseUrl.trim().replaceAll(RegExp(r'/+$'), '');
    if (base.isEmpty) throw const FormatException('Server URL is empty');
    final parsed = Uri.tryParse(base);
    if (parsed == null ||
        !parsed.hasScheme ||
        (parsed.scheme != 'http' && parsed.scheme != 'https') ||
        parsed.host.isEmpty ||
        parsed.userInfo.isNotEmpty) {
      throw const FormatException('Enter a valid http:// or https:// server URL');
    }
    return Uri.parse('$base$path');
  }

  Future<Map<String, dynamic>> _send(
    String baseUrl,
    String path, {
    String? token,
    String method = 'GET',
    Map<String, dynamic>? body,
  }) async {
    final uri = _uri(baseUrl, path);
    final headers = <String, String>{'Accept': 'application/json'};
    if (token != null && token.trim().isNotEmpty) {
      headers['X-Hunter-VST-Token'] = token.trim();
    }
    if (body != null) headers['Content-Type'] = 'application/json';

    late http.Response response;
    try {
      if (method == 'POST') {
        response = await _client
            .post(uri, headers: headers, body: jsonEncode(body))
            .timeout(const Duration(seconds: 20));
      } else {
        response = await _client
            .get(uri, headers: headers)
            .timeout(const Duration(seconds: 15));
      }
    } catch (e) {
      final ambiguity = method == 'POST'
          ? ' POST outcome may be unknown; reconcile with BingX before retrying.'
          : '';
      throw VstApiException('Network request failed: ${e.runtimeType}.$ambiguity');
    }

    dynamic decoded;
    try {
      decoded = jsonDecode(response.body);
    } catch (_) {
      decoded = null;
    }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final detail = decoded is Map
          ? (decoded['detail'] ?? decoded['error'] ?? decoded).toString()
          : 'HTTP ${response.statusCode}';
      throw VstApiException(detail, statusCode: response.statusCode);
    }
    if (decoded is! Map<String, dynamic>) {
      throw VstApiException('Server returned an invalid JSON object');
    }
    return decoded;
  }

  Future<Map<String, dynamic>> status(String baseUrl) =>
      _send(baseUrl, '/api/v1/vst/status');

  Future<Map<String, dynamic>> balance(String baseUrl, String token) =>
      _send(baseUrl, '/api/v1/vst/balance', token: token);

  Future<Map<String, dynamic>> positions(String baseUrl, String token) =>
      _send(baseUrl, '/api/v1/vst/positions', token: token);

  Future<Map<String, dynamic>> orderHistory(
    String baseUrl,
    String token, {
    required String symbol,
    int limit = 50,
  }) =>
      _send(
        baseUrl,
        '/api/v1/vst/orders?symbol=$symbol&limit=$limit',
        token: token,
      );

  Future<Map<String, dynamic>> closePosition(
    String baseUrl,
    String token, {
    required String positionId,
  }) =>
      _send(
        baseUrl,
        '/api/v1/vst/positions/close',
        token: token,
        method: 'POST',
        body: {
          'position_id': positionId,
          'confirmation': 'CLOSE VST DEMO POSITION',
        },
      );

  Future<Map<String, dynamic>> claim(
    String baseUrl,
    String token,
    int amount,
  ) =>
      _send(
        baseUrl,
        '/api/v1/vst/claim',
        token: token,
        method: 'POST',
        body: {'amount': amount, 'confirmation': 'CLAIM VST DEMO FUNDS'},
      );

  Future<Map<String, dynamic>> placeOrder(
    String baseUrl,
    String token, {
    required String symbol,
    required String side,
    required double quantity,
  }) =>
      _send(
        baseUrl,
        '/api/v1/vst/orders',
        token: token,
        method: 'POST',
        body: {
          'symbol': symbol,
          'side': side,
          'quantity': quantity,
          'confirmation': 'PLACE VST DEMO ORDER',
        },
      );

  Future<Map<String, dynamic>> orderStatus(
    String baseUrl,
    String token, {
    required String symbol,
    required String orderId,
  }) =>
      _send(
        baseUrl,
        '/api/v1/vst/orders/${Uri.encodeComponent(orderId)}?symbol=$symbol',
        token: token,
      );

  void close() => _client.close();
}

class VstApiException implements Exception {
  const VstApiException(this.message, {this.statusCode});

  final String message;
  final int? statusCode;

  @override
  String toString() => message;
}


