double _d(dynamic v, [double fallback = 0.0]) {
  if (v is num) return v.toDouble();
  if (v is String) return double.tryParse(v) ?? fallback;
  return fallback;
}

double? _dn(dynamic v) {
  if (v is num) return v.toDouble();
  if (v is String) return double.tryParse(v);
  return null;
}

String _s(dynamic v, [String fallback = '']) => v == null ? fallback : v.toString();

List<String> _ls(dynamic v) =>
    v is List ? v.map((e) => e.toString()).toList() : <String>[];

Map<String, dynamic> _m(dynamic v) =>
    v is Map ? Map<String, dynamic>.from(v) : <String, dynamic>{};

class TradePlan {
  final String direction;
  final double entryLow;
  final double entryHigh;
  final double entryMid;
  final double stopLoss;
  final double tp1;
  final double tp2;
  final double tp3;
  final double riskReward;
  final double riskPct;
  final double atr;
  final List<double> rrTargets;

  const TradePlan({
    required this.direction,
    required this.entryLow,
    required this.entryHigh,
    required this.entryMid,
    required this.stopLoss,
    required this.tp1,
    required this.tp2,
    required this.tp3,
    required this.riskReward,
    required this.riskPct,
    required this.atr,
    required this.rrTargets,
  });

  factory TradePlan.fromJson(Map<String, dynamic> j) {
    final low = _d(j['entry_low']);
    final high = _d(j['entry_high']);
    return TradePlan(
      direction: _s(j['direction'], 'LONG'),
      entryLow: low,
      entryHigh: high,
      entryMid: j['entry_mid'] != null ? _d(j['entry_mid']) : (low + high) / 2,
      stopLoss: _d(j['stop_loss']),
      tp1: _d(j['tp1']),
      tp2: _d(j['tp2']),
      tp3: _d(j['tp3']),
      riskReward: _d(j['risk_reward']),
      riskPct: _d(j['risk_pct']),
      atr: _d(j['atr']),
      rrTargets: j['rr_targets'] is List
          ? (j['rr_targets'] as List).map((e) => _d(e)).toList()
          : const [1.5, 2.5, 4.0],
    );
  }
}

class SignalModel {
  final String id;
  final String createdAt;
  final String symbol;
  final String exchange;
  final String marketType;
  final String direction;
  final String state;
  final String status;
  final double score;
  final String category;
  final double confidence;
  final double price;
  final TradePlan plan;
  final String holdingPeriod;
  final List<String> timeframesSupported;
  final List<String> reasonsForSignal;
  final List<String> reasonsMayFail;
  final List<String> invalidationConditions;
  final Map<String, dynamic> btcCondition;
  final Map<String, dynamic> scoreBreakdown;
  final Map<String, dynamic> evidence;
  final Map<String, dynamic> timeframeBias;
  final List<Map<String, dynamic>> newsItems;
  final int? dataFreshnessSec;
  final Map<String, dynamic> raw;

  const SignalModel({
    required this.id,
    required this.createdAt,
    required this.symbol,
    required this.exchange,
    required this.marketType,
    required this.direction,
    required this.state,
    required this.status,
    required this.score,
    required this.category,
    required this.confidence,
    required this.price,
    required this.plan,
    required this.holdingPeriod,
    required this.timeframesSupported,
    required this.reasonsForSignal,
    required this.reasonsMayFail,
    required this.invalidationConditions,
    required this.btcCondition,
    required this.scoreBreakdown,
    required this.evidence,
    required this.timeframeBias,
    required this.newsItems,
    required this.dataFreshnessSec,
    required this.raw,
  });

  factory SignalModel.fromJson(Map<String, dynamic> j) {
    final planJson = _m(j['plan']);
    if (!planJson.containsKey('direction')) planJson['direction'] = _s(j['direction'], 'LONG');
    return SignalModel(
      id: _s(j['id']),
      createdAt: _s(j['created_at']),
      symbol: _s(j['symbol']),
      exchange: _s(j['exchange']),
      marketType: _s(j['market_type']),
      direction: _s(j['direction'], 'LONG'),
      state: _s(j['state'], 'EARLY'),
      status: _s(j['status'], 'ACTIVE'),
      score: _d(j['opportunity_score']),
      category: _s(j['category']),
      confidence: _d(j['confidence']),
      price: _d(j['price']),
      plan: TradePlan.fromJson(planJson),
      holdingPeriod: _s(j['holding_period']),
      timeframesSupported: _ls(j['timeframes_supported']),
      reasonsForSignal: _ls(j['reasons_for_signal']),
      reasonsMayFail: _ls(j['reasons_signal_may_fail']),
      invalidationConditions: _ls(j['invalidation_conditions']),
      btcCondition: _m(j['btc_condition']),
      scoreBreakdown: _m(j['score_breakdown']),
      evidence: _m(j['evidence']),
      timeframeBias: _m(j['timeframe_bias']),
      newsItems: (j['news_items'] is List)
          ? (j['news_items'] as List).map((e) => _m(e)).toList()
          : const [],
      dataFreshnessSec: j['data_freshness_sec'] is num ? (j['data_freshness_sec'] as num).toInt() : null,
      raw: j,
    );
  }

  /// Build from the flat summary row returned by /api/v1/signals and signal_history.
  factory SignalModel.fromSummary(Map<String, dynamic> j) {
    final low = _d(j['entry_low']);
    final high = _d(j['entry_high']);
    final plan = TradePlan(
      direction: _s(j['direction'], 'LONG'),
      entryLow: low,
      entryHigh: high,
      entryMid: (low + high) / 2,
      stopLoss: _d(j['stop_loss']),
      tp1: _d(j['tp1']),
      tp2: _d(j['tp2']),
      tp3: _d(j['tp3']),
      riskReward: _d(j['risk_reward']),
      riskPct: 0,
      atr: _d(j['atr']),
      rrTargets: const [1.5, 2.5, 4.0],
    );
    return SignalModel(
      id: _s(j['id']),
      createdAt: _s(j['created_at']),
      symbol: _s(j['symbol']),
      exchange: _s(j['exchange']),
      marketType: _s(j['market_type']),
      direction: _s(j['direction'], 'LONG'),
      state: _s(j['state'], 'EARLY'),
      status: _s(j['status'], 'ACTIVE'),
      score: _d(j['opportunity_score']),
      category: _s(j['category']),
      confidence: _d(j['confidence']),
      price: _d(j['price']),
      plan: plan,
      holdingPeriod: _s(j['holding_period']),
      timeframesSupported: _ls(j['timeframes_supported']),
      reasonsForSignal: _ls(j['reasons_for_signal']),
      reasonsMayFail: _ls(j['reasons_signal_may_fail']),
      invalidationConditions: _ls(j['invalidation_conditions']),
      btcCondition: _m(j['btc_condition']),
      scoreBreakdown: _m(j['score_breakdown']),
      evidence: _m(j['evidence']),
      timeframeBias: _m(j['timeframe_bias']),
      newsItems: const [],
      dataFreshnessSec: j['data_freshness_sec'] is num ? (j['data_freshness_sec'] as num).toInt() : null,
      raw: j,
    );
  }

  String get key => '$exchange:$marketType:$symbol';
  bool get isLong => direction == 'LONG';
}

class Opportunity {
  final String symbol;
  final String exchange;
  final String marketType;
  final double price;
  final double score;
  final String category;
  final double confidence;
  final String direction;
  final String? state;
  final bool hasSignal;
  final List<String> timeframesSupported;
  final String generatedAt;

  const Opportunity({
    required this.symbol,
    required this.exchange,
    required this.marketType,
    required this.price,
    required this.score,
    required this.category,
    required this.confidence,
    required this.direction,
    required this.state,
    required this.hasSignal,
    required this.timeframesSupported,
    required this.generatedAt,
  });

  factory Opportunity.fromJson(Map<String, dynamic> j) {
    return Opportunity(
      symbol: _s(j['symbol']),
      exchange: _s(j['exchange']),
      marketType: _s(j['market_type']),
      price: _d(j['price']),
      score: _d(j['score'] ?? j['opportunity_score']),
      category: _s(j['category']),
      confidence: _d(j['confidence']),
      direction: _s(j['direction'], 'NEUTRAL'),
      state: j['state']?.toString(),
      hasSignal: j['has_signal'] == true || j['status'] != null,
      timeframesSupported: _ls(j['timeframes_supported']),
      generatedAt: _s(j['generated_at'] ?? j['created_at']),
    );
  }

  String get key => '$exchange:$marketType:$symbol';
}

class MarketCondition {
  final bool available;
  final String marketCondition;
  final String btcTrend;
  final double? btcChange1h;
  final double? btcChange24h;
  final String volatilityRegime;
  final bool riskOff;
  final double? correlation;
  final double? btcPrice;
  final List<String> reasons;

  const MarketCondition({
    required this.available,
    required this.marketCondition,
    required this.btcTrend,
    this.btcChange1h,
    this.btcChange24h,
    required this.volatilityRegime,
    required this.riskOff,
    this.correlation,
    this.btcPrice,
    required this.reasons,
  });

  factory MarketCondition.empty() => const MarketCondition(
        available: false,
        marketCondition: 'unknown',
        btcTrend: 'unknown',
        volatilityRegime: 'unknown',
        riskOff: false,
        reasons: [],
      );

  factory MarketCondition.fromJson(Map<String, dynamic> j) {
    if (j.isEmpty) return MarketCondition.empty();
    return MarketCondition(
      available: j['available'] == true,
      marketCondition: _s(j['market_condition'], 'unknown'),
      btcTrend: _s(j['btc_trend'], 'unknown'),
      btcChange1h: _dn(j['btc_change_1h_pct']),
      btcChange24h: _dn(j['btc_change_24h_pct']),
      volatilityRegime: _s(j['volatility_regime'], 'unknown'),
      riskOff: j['risk_off'] == true,
      correlation: _dn(j['correlation_with_btc']),
      btcPrice: _dn(j['btc_price']),
      reasons: _ls(j['reasons']),
    );
  }
}

class MarketRow {
  final String symbol;
  final String exchange;
  final String marketType;
  final double price;
  final double change24h;
  final double quoteVolume24h;

  const MarketRow({
    required this.symbol,
    required this.exchange,
    required this.marketType,
    required this.price,
    required this.change24h,
    required this.quoteVolume24h,
  });

  factory MarketRow.fromJson(Map<String, dynamic> j) => MarketRow(
        symbol: _s(j['symbol']),
        exchange: _s(j['exchange']),
        marketType: _s(j['market_type']),
        price: _d(j['price']),
        change24h: _d(j['change_24h']),
        quoteVolume24h: _d(j['quote_volume_24h']),
      );

  String get key => '$exchange:$marketType:$symbol';
}

class NewsItem {
  final String title;
  final String url;
  final String source;
  final String publishedAt;
  final String classification;
  final double sentiment;
  final List<String> symbols;

  const NewsItem({
    required this.title,
    required this.url,
    required this.source,
    required this.publishedAt,
    required this.classification,
    required this.sentiment,
    required this.symbols,
  });

  factory NewsItem.fromJson(Map<String, dynamic> j) => NewsItem(
        title: _s(j['title']),
        url: _s(j['url']),
        source: _s(j['source']),
        publishedAt: _s(j['published_at']),
        classification: _s(j['classification'], 'unverified'),
        sentiment: _d(j['sentiment']),
        symbols: _ls(j['symbols']),
      );
}

class AppNotification {
  final String id;
  final String title;
  final String body;
  final DateTime time;
  final String? signalId;

  const AppNotification({
    required this.id,
    required this.title,
    required this.body,
    required this.time,
    this.signalId,
  });

  factory AppNotification.fromJson(Map<String, dynamic> j) => AppNotification(
        id: _s(j['id']),
        title: _s(j['title']),
        body: _s(j['body']),
        time: DateTime.tryParse(_s(j['time'])) ?? DateTime.now(),
        signalId: j['signalId']?.toString(),
      );

  Map<String, dynamic> toJson() => {
        'id': id,
        'title': title,
        'body': body,
        'time': time.toIso8601String(),
        'signalId': signalId,
      };
}
