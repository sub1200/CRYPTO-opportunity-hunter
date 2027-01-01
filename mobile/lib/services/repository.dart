import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/models.dart';
import 'prefs.dart';

class ApiException implements Exception {
  final String message;
  ApiException(this.message);
  @override
  String toString() => message;
}

class DataBundle {
  final DateTime? generatedAt;
  final Map<String, dynamic> scan;
  final MarketCondition condition;
  final List<Opportunity> opportunities;
  final List<SignalModel> signals;
  final List<SignalModel> history;
  final List<MarketRow> markets;
  final List<NewsItem> news;
  final Map<String, dynamic> performance;
  final Map<String, dynamic> analyses;
  final List<String> limitations;

  const DataBundle({
    required this.generatedAt,
    required this.scan,
    required this.condition,
    required this.opportunities,
    required this.signals,
    required this.history,
    required this.markets,
    required this.news,
    required this.performance,
    required this.analyses,
    required this.limitations,
  });
}

class Repository {
  final Prefs prefs;
  Repository(this.prefs);

  static const Duration _timeout = Duration(seconds: 20);

  String get _artifacts => prefs.artifactsBaseUrl.replaceAll(RegExp(r'/+$'), '');
  String get _api => prefs.apiBaseUrl.replaceAll(RegExp(r'/+$'), '');

  /// Adds a unique query parameter so GitHub's raw-content CDN and intermediate
  /// caches cannot keep returning an older JSON artifact after a manual refresh.
  static Uri cacheBustedUri(String url, {int? nonce}) {
    final uri = Uri.parse(url);
    return uri.replace(queryParameters: {
      ...uri.queryParameters,
      '_refresh': (nonce ?? DateTime.now().microsecondsSinceEpoch).toString(),
    });
  }

  Future<Map<String, dynamic>> _getJson(String url) async {
    final http.Response resp;
    try {
      resp = await http
          .get(cacheBustedUri(url), headers: {
            'Accept': 'application/json',
            'Cache-Control': 'no-cache, no-store, max-age=0',
            'Pragma': 'no-cache',
          })
          .timeout(_timeout);
    } on TimeoutException {
      throw ApiException('Request timed out');
    } catch (e) {
      throw ApiException('Network error (${e.runtimeType})');
    }
    if (resp.statusCode != 200) {
      throw ApiException('HTTP ${resp.statusCode}');
    }
    final dynamic decoded = jsonDecode(utf8.decode(resp.bodyBytes));
    if (decoded is Map<String, dynamic>) return decoded;
    throw ApiException('Unexpected response format');
  }

  Future<Map<String, dynamic>> _safeGet(String url) async {
    try {
      return await _getJson(url);
    } catch (_) {
      return <String, dynamic>{};
    }
  }

  Future<DataBundle> fetchLatest() async {
    if (prefs.dataSource == 'api') return _fetchFromApi();
    final j = await _getJson('$_artifacts/latest.json');
    return _fromLatest(j);
  }

  DataBundle _fromLatest(Map<String, dynamic> j) => fromLatestJson(j);

  /// Parses the `latest.json` artifact published by the scan workflow.
  static DataBundle fromLatestJson(Map<String, dynamic> j) {
    Map<String, dynamic> asMap(dynamic v) =>
        v is Map ? Map<String, dynamic>.from(v) : <String, dynamic>{};
    final scan = asMap(j['scan']);
    final scanFinishedAt = DateTime.tryParse((scan['finished_at'] ?? '').toString());
    final generatedAt = scanFinishedAt ??
        DateTime.tryParse((j['generated_at'] ?? '').toString());
    return DataBundle(
      generatedAt: generatedAt,
      scan: scan,
      condition: MarketCondition.fromJson(asMap(j['market_condition'])),
      opportunities: (j['opportunities'] as List? ?? [])
          .map((e) => Opportunity.fromJson(asMap(e)))
          .toList(),
      signals: (j['signals'] as List? ?? [])
          .map((e) => SignalModel.fromJson(asMap(e)))
          .toList(),
      history: (j['signal_history'] as List? ?? [])
          .map((e) => SignalModel.fromSummary(asMap(e)))
          .toList(),
      markets: (j['markets'] as List? ?? [])
          .map((e) => MarketRow.fromJson(asMap(e)))
          .toList(),
      news: (j['news'] as List? ?? []).map((e) => NewsItem.fromJson(asMap(e))).toList(),
      performance: asMap(j['performance']),
      analyses: asMap(j['analyses']),
      limitations: (j['limitations'] as List? ?? []).map((e) => e.toString()).toList(),
    );
  }

  /// Returns the time of the underlying market scan, never the API request time.
  /// A successful HTTP refresh does not mean the market data itself is fresh.
  static DateTime? apiDataTimestamp(Map<String, dynamic> health) {
    final lastScan = health['last_scan'];
    if (lastScan is! Map) return null;
    return DateTime.tryParse((lastScan['finished_at'] ?? '').toString());
  }

  Future<DataBundle> _fetchFromApi() async {
    final results = await Future.wait<Map<String, dynamic>>([
      _getJson('$_api/api/v1/opportunities?limit=80'),
      _getJson('$_api/api/v1/signals?status=ACTIVE&limit=50'),
      _getJson('$_api/api/v1/signals?limit=120'),
      _safeGet('$_api/api/v1/markets?limit=200'),
      _safeGet('$_api/api/v1/performance'),
      _safeGet('$_api/api/v1/regime'),
      _safeGet('$_api/api/v1/news?limit=20'),
      _safeGet('$_api/health'),
    ]);
    Map<String, dynamic> asMap(dynamic v) =>
        v is Map ? Map<String, dynamic>.from(v) : <String, dynamic>{};

    final health = results[7];
    final scan = asMap(health['last_scan']);
    final lastScan = <String, dynamic>{
      'status': scan['status'],
      'finished_at': scan['finished_at'],
      'symbols_scanned': scan['symbols_scanned'],
      'errors': scan['errors'] ?? [],
    };

    return DataBundle(
      generatedAt: apiDataTimestamp(health),
      scan: lastScan,
      condition: MarketCondition.fromJson(asMap(results[5]['regime'])),
      opportunities: (results[0]['items'] as List? ?? [])
          .map((e) => Opportunity.fromJson(asMap(e)))
          .toList(),
      signals: (results[1]['items'] as List? ?? [])
          .map((e) => SignalModel.fromSummary(asMap(e)))
          .toList(),
      history: (results[2]['items'] as List? ?? [])
          .map((e) => SignalModel.fromSummary(asMap(e)))
          .toList(),
      markets: (results[3]['items'] as List? ?? [])
          .map((e) => MarketRow.fromJson(asMap(e)))
          .toList(),
      news: (results[6]['items'] as List? ?? [])
          .map((e) => NewsItem.fromJson(asMap(e)))
          .toList(),
      performance: {
        'paper': asMap(results[4]['paper']),
        'backtest': results[4]['backtest'],
      },
      analyses: <String, dynamic>{},
      limitations: const [
        'Analysis only. Not financial advice.',
        'GitHub Actions scheduled jobs are not a 24/7 server.',
      ],
    );
  }

  Future<Map<String, dynamic>?> fetchAnalysis(
      String symbol, String exchange, String marketType) async {
    try {
      return await _getJson(
          '$_api/api/v1/analysis/$symbol?exchange=$exchange&market_type=$marketType&live=true');
    } catch (_) {
      return null;
    }
  }

  Future<Map<String, dynamic>?> fetchSignal(String id) async {
    try {
      return await _getJson('$_api/api/v1/signals/$id');
    } catch (_) {
      return null;
    }
  }

  Future<Map<String, dynamic>> fetchCharts() async {
    final j = await _getJson('$_artifacts/charts.json');
    return j['items'] is Map ? Map<String, dynamic>.from(j['items'] as Map) : <String, dynamic>{};
  }

  Future<List<List<double>>> fetchCandles(
      String symbol, String exchange, String marketType, String timeframe) async {
    final j = await _getJson(
        '$_api/api/v1/candles/$symbol?exchange=$exchange&market_type=$marketType&timeframe=$timeframe&limit=200');
    return parseCandles(j['candles']);
  }

  static List<List<double>> parseCandles(dynamic raw) {
    final out = <List<double>>[];
    if (raw is! List) return out;

    for (final candle in raw) {
      // CCXT OHLCV rows must contain timestamp, OHLC prices and volume.
      if (candle is! List || candle.length != 6) continue;
      final values = <double>[];
      var valid = true;
      for (final value in candle) {
        final parsed = value is num ? value.toDouble() : double.tryParse('$value');
        if (parsed == null || !parsed.isFinite) {
          valid = false;
          break;
        }
        values.add(parsed);
      }
      if (!valid) continue;

      final timestamp = values[0];
      final open = values[1];
      final high = values[2];
      final low = values[3];
      final close = values[4];
      final volume = values[5];
      if (timestamp <= 0 ||
          timestamp != timestamp.roundToDouble() ||
          open <= 0 ||
          high <= 0 ||
          low <= 0 ||
          close <= 0 ||
          volume < 0 ||
          high < [open, low, close].reduce((a, b) => a > b ? a : b) ||
          low > [open, high, close].reduce((a, b) => a < b ? a : b)) {
        continue;
      }
      out.add(values);
    }
    return out;
  }
}
