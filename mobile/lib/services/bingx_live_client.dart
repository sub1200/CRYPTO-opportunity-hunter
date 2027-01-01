import 'dart:async';
import 'dart:convert';

import 'package:web_socket_channel/web_socket_channel.dart';

/// Reconnecting client for the app's read-only BingX market stream proxy.
class BingXLiveClient {
  final StreamController<Map<String, dynamic>> _events =
      StreamController<Map<String, dynamic>>.broadcast();

  WebSocketChannel? _channel;
  StreamSubscription<dynamic>? _subscription;
  Timer? _retryTimer;
  Uri? _uri;
  Duration _retryDelay = const Duration(seconds: 1);
  bool _disposed = false;
  bool _connecting = false;

  Stream<Map<String, dynamic>> get events => _events.stream;

  static Uri buildUri(String apiBaseUrl, String marketType, List<String> channels) {
    if (marketType != 'spot' && marketType != 'swap') {
      throw ArgumentError.value(marketType, 'marketType');
    }
    if (channels.isEmpty || channels.length > 200) {
      throw ArgumentError.value(channels.length, 'channels', 'must be between 1 and 200');
    }
    final base = Uri.parse(apiBaseUrl.trim());
    if (base.scheme != 'http' && base.scheme != 'https' &&
        base.scheme != 'ws' && base.scheme != 'wss') {
      throw ArgumentError('API URL must use http(s) or ws(s)');
    }
    final scheme = base.scheme == 'https' || base.scheme == 'wss' ? 'wss' : 'ws';
    return base.replace(
      scheme: scheme,
      path: '/ws/v1/market',
      queryParameters: {
        'market_type': marketType,
        'channels': channels.toSet().join(','),
      },
    );
  }

  static Map<String, dynamic>? parseFrame(dynamic frame) {
    try {
      final decoded = jsonDecode(frame is String ? frame : utf8.decode(frame as List<int>));
      if (decoded is Map) return Map<String, dynamic>.from(decoded);
    } catch (_) {
      return null;
    }
    return null;
  }

  /// Extract a valid positive last-traded price from BingX ticker payloads.
  /// BingX may wrap the ticker object in a one-element data list.
  static double? tickerPrice(Map<String, dynamic> event) {
    final raw = event['data'];
    final data = raw is Map
        ? Map<String, dynamic>.from(raw)
        : raw is List && raw.isNotEmpty && raw.first is Map
            ? Map<String, dynamic>.from(raw.first as Map)
            : <String, dynamic>{};
    final rawPrice = data['lastPrice'] ?? data['last'] ?? data['close'] ?? data['c'];
    final price = rawPrice is num ? rawPrice.toDouble() : double.tryParse('$rawPrice');
    if (price == null || !price.isFinite || price <= 0) return null;
    return price;
  }

  void connect(Uri uri) {
    if (_disposed) throw StateError('BingXLiveClient has been disposed');
    _uri = uri;
    _retryTimer?.cancel();
    _retryTimer = null;
    unawaited(_open());
  }

  Future<void> _open() async {
    if (_disposed || _connecting || _uri == null) return;
    _connecting = true;
    try {
      final channel = WebSocketChannel.connect(_uri!);
      _channel = channel;
      await channel.ready.timeout(const Duration(seconds: 10));
      if (_disposed) {
        await channel.sink.close();
        return;
      }
      _events.add({'_status': 'connected'});
      _subscription = channel.stream.listen(
        (frame) {
          final event = parseFrame(frame);
          if (event != null) {
            _retryDelay = const Duration(seconds: 1);
            _events.add(event);
          }
        },
        onError: (_) => _scheduleReconnect(),
        onDone: _scheduleReconnect,
        cancelOnError: true,
      );
    } catch (_) {
      _scheduleReconnect();
    } finally {
      _connecting = false;
    }
  }

  void _scheduleReconnect() {
    if (_disposed || _retryTimer != null || _uri == null) return;
    _events.add({'_status': 'reconnecting'});
    unawaited(_subscription?.cancel() ?? Future<void>.value());
    _subscription = null;
    unawaited(_channel?.sink.close() ?? Future<void>.value());
    _channel = null;
    final seconds = _retryDelay.inSeconds;
    _retryTimer = Timer(_retryDelay, () {
      _retryTimer = null;
      unawaited(_open());
    });
    _retryDelay = Duration(seconds: seconds * 2 > 30 ? 30 : seconds * 2);
  }

  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    _retryTimer?.cancel();
    _retryTimer = null;
    await _subscription?.cancel();
    _subscription = null;
    await _channel?.sink.close();
    _channel = null;
    await _events.close();
  }
}
