import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../state/app_state.dart';
import '../widgets/candle_chart.dart';
import '../widgets/common.dart';

class CoinDetailScreen extends StatefulWidget {
  final String symbol;
  final String exchange;
  final String marketType;
  final Opportunity? opportunity;

  const CoinDetailScreen({
    super.key,
    required this.symbol,
    required this.exchange,
    required this.marketType,
    this.opportunity,
  });

  @override
  State<CoinDetailScreen> createState() => _CoinDetailScreenState();
}

class _CoinDetailScreenState extends State<CoinDetailScreen> {
  Future<Map<String, dynamic>?>? _analysisFuture;
  Future<List<List<double>>>? _candlesFuture;
  String _timeframe = '1h';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final state = context.read<AppState>();
    _analysisFuture ??=
        state.analysisFor(widget.symbol, widget.exchange, widget.marketType);
    _candlesFuture ??= state.candlesFor(
        widget.symbol, widget.exchange, widget.marketType, _timeframe);
  }

  void _changeTimeframe(String tf) {
    setState(() {
      _timeframe = tf;
      _candlesFuture = context
          .read<AppState>()
          .candlesFor(widget.symbol, widget.exchange, widget.marketType, tf);
    });
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final key = '${widget.exchange}:${widget.marketType}:${widget.symbol}';
    final watched = state.isWatched(key);

    return Scaffold(
      appBar: AppBar(
        title: Text(widget.symbol),
        actions: [
          IconButton(
            tooltip: watched ? L.t(lang, 'removeFromWatchlist') : L.t(lang, 'addToWatchlist'),
            icon: Icon(watched ? Icons.star : Icons.star_border, color: AppColors.warn),
            onPressed: () => state.toggleWatchlist(key),
          ),
        ],
      ),
      body: FutureBuilder<Map<String, dynamic>?>(
        future: _analysisFuture,
        builder: (context, snap) {
          final analysis = snap.data;
          return ListView(
            padding: const EdgeInsets.fromLTRB(14, 8, 14, 30),
            children: [
              _headerCard(context, lang, analysis),
              _chartCard(lang),
              if (snap.connectionState == ConnectionState.waiting)
                const Padding(
                  padding: EdgeInsets.all(24),
                  child: Center(child: CircularProgressIndicator()),
                ),
              if (analysis != null)
                ..._analysisSections(state, lang, analysis)
              else if (snap.connectionState == ConnectionState.done)
                SectionCard(
                  child: Text(L.t(lang, 'noAnalysis'),
                      style: const TextStyle(fontSize: 12, color: AppColors.muted)),
                ),
            ],
          );
        },
      ),
    );
  }

  // ---------------------------------------------------------------- header
  Widget _headerCard(BuildContext context, String lang, Map<String, dynamic>? analysis) {
    final opp = widget.opportunity;
    final state = context.watch<AppState>();
    MarketRow? market;
    for (final m in state.bundle?.markets ?? const <MarketRow>[]) {
      if (m.symbol == widget.symbol &&
          m.exchange == widget.exchange &&
          m.marketType == widget.marketType) {
        market = m;
        break;
      }
    }
    final livePrice = state.livePriceFor(
      widget.exchange, widget.marketType, widget.symbol);
    final price = livePrice ?? (analysis != null
        ? dblOrNull(analysis['price'])
        : (opp?.price ?? market?.price));
    final score = analysis != null
        ? dblOrNull(analysis['score'])
        : opp?.score;
    final direction = analysis != null
        ? '${analysis['direction'] ?? '—'}'
        : (opp?.direction ?? '—');
    final confidence = analysis != null
        ? dblOrNull(analysis['confidence'])
        : opp?.confidence;
    final category = analysis != null
        ? '${analysis['category'] ?? ''}'
        : (opp?.category ?? '');
    final stateStr = analysis != null ? analysis['state']?.toString() : opp?.state;

    return SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(widget.symbol,
                        style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                    const SizedBox(height: 3),
                    Text('${widget.exchange} · ${widget.marketType}',
                        style: const TextStyle(fontSize: 12, color: AppColors.muted)),
                    Row(
                      children: [
                        Text(fmtPrice(price),
                            style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
                        if (livePrice != null) ...[
                          const SizedBox(width: 7),
                          const Pill('LIVE', color: AppColors.bull, filled: true),
                        ],
                      ],
                    ),
                    if (market != null)
                      Text(fmtSignedPct(market.change24h),
                          style: TextStyle(
                            fontSize: 12,
                            color: market.change24h >= 0 ? AppColors.bull : AppColors.bear,
                          )),
                  ],
                ),
              ),
              if (score != null) ScoreBadge(score: score, size: 54),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              if (direction == 'LONG' || direction == 'SHORT')
                Pill(direction, color: directionColor(direction), filled: true),
              if (category.isNotEmpty) Pill(category, color: scoreColor(score ?? 0)),
              if (confidence != null) Pill('conf ${confidence.toStringAsFixed(0)}', color: AppColors.accent),
              if (stateStr != null && stateStr.isNotEmpty) Pill(stateStr, color: AppColors.muted),
            ],
          ),
        ],
      ),
    );
  }

  // ---------------------------------------------------------------- chart
  Widget _chartCard(String lang) {
    return SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(L.t(lang, 'chartTimeframe'),
                  style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700)),
              const Spacer(),
              ...['15m', '1h', '4h'].map(
                (tf) => Padding(
                  padding: const EdgeInsets.only(left: 6),
                  child: GestureDetector(
                    onTap: () => _changeTimeframe(tf),
                    child: Pill(
                      tf,
                      color: tf == _timeframe ? AppColors.accent : AppColors.muted,
                      filled: tf == _timeframe,
                    ),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          FutureBuilder<List<List<double>>>(
            future: _candlesFuture,
            builder: (context, cs) {
              if (cs.connectionState == ConnectionState.waiting) {
                return const SizedBox(
                  height: 250,
                  child: Center(child: CircularProgressIndicator()),
                );
              }
              final candles = cs.data ?? const <List<double>>[];
              if (candles.isEmpty) {
                return SizedBox(
                  height: 120,
                  child: Center(
                    child: Text(L.t(lang, 'noChartData'),
                        style: const TextStyle(color: AppColors.muted, fontSize: 12)),
                  ),
                );
              }
              return CandleChart(candles: candles);
            },
          ),
        ],
      ),
    );
  }

  // ---------------------------------------------------------------- analysis sections
  List<Widget> _analysisSections(AppState state, String lang, Map<String, dynamic> a) {
    final widgets = <Widget>[];
    final tfs = a['timeframes'] is Map
        ? Map<String, dynamic>.from(a['timeframes'] as Map)
        : <String, dynamic>{};
    final agg = a['aggregation'] is Map
        ? Map<String, dynamic>.from(a['aggregation'] as Map)
        : <String, dynamic>{};

    if (tfs.isNotEmpty) {
      final supporting = (agg['supporting'] as List? ?? []).join(', ');
      final opposing = (agg['opposing'] as List? ?? []).join(', ');
      widgets.add(
        SectionCard(
          title: L.t(lang, 'analysisTimeframes'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  Pill('${L.t(lang, 'direction')}: ${agg['direction'] ?? '—'}',
                      color: directionColor('${agg['direction']}'), filled: true),
                  if (supporting.isNotEmpty)
                    Pill('${L.t(lang, 'timeframes')}: $supporting', color: AppColors.bull),
                  if (opposing.isNotEmpty) Pill('opposing: $opposing', color: AppColors.bear),
                  Pill('agreement ${dbl(agg['agreement']).toStringAsFixed(2)}',
                      color: AppColors.accent),
                ],
              ),
              const SizedBox(height: 10),
              ...tfs.entries.map(
                (e) => _tfRow(e.key, Map<String, dynamic>.from(e.value as Map)),
              ),
            ],
          ),
        ),
      );
    }

    final breakdown = a['score_breakdown'] is Map
        ? Map<String, dynamic>.from(a['score_breakdown'] as Map)
        : <String, dynamic>{};
    if (breakdown.isNotEmpty) widgets.add(_breakdownCard(lang, breakdown));

    final deriv = a['derivatives'] is Map
        ? Map<String, dynamic>.from(a['derivatives'] as Map)
        : <String, dynamic>{};
    if (deriv.isNotEmpty) {
      String val(dynamic v, {String suffix = '', int digits = 2}) {
        final d = dblOrNull(v);
        if (d == null) return L.t(lang, 'unavailable');
        return '${d.toStringAsFixed(digits)}$suffix';
      }

      widgets.add(
        SectionCard(
          title: L.t(lang, 'derivatives'),
          child: Column(
            children: [
              KvRow(L.t(lang, 'funding'), val(deriv['funding_rate_pct'], suffix: '%', digits: 4)),
              KvRow(L.t(lang, 'openInterest'),
                  deriv['open_interest'] != null
                      ? fmtCompact(dbl(deriv['open_interest']))
                      : L.t(lang, 'unavailable')),
              KvRow('OI 1h', val(deriv['oi_change_1h_pct'], suffix: '%')),
              KvRow('OI 4h', val(deriv['oi_change_4h_pct'], suffix: '%')),
              KvRow(L.t(lang, 'lsRatio'),
                  deriv['long_short_ratio'] != null
                      ? dbl(deriv['long_short_ratio']).toStringAsFixed(2)
                      : L.t(lang, 'unavailable')),
            ],
          ),
        ),
      );
    }

    final regime = a['btc_regime'] is Map
        ? Map<String, dynamic>.from(a['btc_regime'] as Map)
        : <String, dynamic>{};
    if (regime.isNotEmpty && regime['available'] == true) {
      widgets.add(
        SectionCard(
          title: L.t(lang, 'btcCondition'),
          child: Column(
            children: [
              KvRow(L.t(lang, 'marketCondition'), '${regime['market_condition'] ?? '—'}'),
              KvRow(L.t(lang, 'btcTrend'),
                  '${regime['btc_trend'] ?? '—'} · ${fmtSignedPct(dblOrNull(regime['btc_change_24h_pct']))} 24h'),
              KvRow(L.t(lang, 'volatility'), '${regime['volatility_regime'] ?? '—'}'),
              KvRow(L.t(lang, 'riskOff'), regime['risk_off'] == true ? 'yes' : 'no'),
            ],
          ),
        ),
      );
    }

    final base = widget.symbol.split('/').first.toUpperCase();
    final news = (state.bundle?.news ?? const <NewsItem>[])
        .where((n) =>
            n.symbols.contains(base) ||
            (base.length >= 3 && n.title.toUpperCase().contains(base)))
        .take(6)
        .toList();
    if (news.isNotEmpty) {
      widgets.add(
        SectionCard(
          title: L.t(lang, 'news'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: news.map((n) {
              return Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(n.title,
                        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
                    const SizedBox(height: 3),
                    Text(
                      '${n.source} · ${n.classification} · ${fmtDateTime(n.publishedAt)}',
                      style: const TextStyle(fontSize: 11, color: AppColors.muted),
                    ),
                  ],
                ),
              );
            }).toList(),
          ),
        ),
      );
    }

    return widgets;
  }

  Widget _tfRow(String tf, Map<String, dynamic> v) {
    final ind = v['indicators'] is Map
        ? Map<String, dynamic>.from(v['indicators'] as Map)
        : <String, dynamic>{};
    final st = v['structure'] is Map
        ? Map<String, dynamic>.from(v['structure'] as Map)
        : <String, dynamic>{};
    final vol = v['volume'] is Map
        ? Map<String, dynamic>.from(v['volume'] as Map)
        : <String, dynamic>{};
    final bias = '${v['bias'] ?? 'neutral'}';
    final color = bias == 'bullish'
        ? AppColors.bull
        : (bias == 'bearish' ? AppColors.bear : AppColors.muted);
    final rsi = dblOrNull(ind['rsi_14']);
    final adx = dblOrNull(ind['adx_14']);
    final rvol = dblOrNull(vol['rvol']);
    final atrPct = dblOrNull(ind['atr_pct']);

    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: AppColors.cardAlt.withOpacity(0.5),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              SizedBox(
                width: 42,
                child: Text(tf, style: const TextStyle(fontWeight: FontWeight.w800)),
              ),
              Pill(bias.toUpperCase(), color: color, filled: true),
              const Spacer(),
              Text(
                dbl(v['signed_score']).toStringAsFixed(0),
                style: TextStyle(color: color, fontWeight: FontWeight.w700),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Wrap(
            spacing: 10,
            runSpacing: 3,
            children: [
              Text('${st['trend'] ?? '—'}', style: _miniStyle),
              if (st['bos'] != null) Text('BOS: ${st['bos']}', style: _miniStyle),
              if (st['choch'] != null) Text('CHOCH: ${st['choch']}', style: _miniStyle),
              if (st['sweep'] != null) Text('Sweep: ${st['sweep']}', style: _miniStyle),
              Text('RSI ${rsi != null ? rsi.toStringAsFixed(1) : '—'}', style: _miniStyle),
              Text('ADX ${adx != null ? adx.toStringAsFixed(1) : '—'}', style: _miniStyle),
              Text('RVOL ${rvol != null ? rvol.toStringAsFixed(2) : '—'}', style: _miniStyle),
              Text('ATR% ${atrPct != null ? atrPct.toStringAsFixed(2) : '—'}',
                  style: _miniStyle),
            ],
          ),
        ],
      ),
    );
  }

  Widget _breakdownCard(String lang, Map<String, dynamic> breakdown) {
    final comps = breakdown['components'] is List ? breakdown['components'] as List : const [];
    final explanation =
        breakdown['explanation'] is List ? breakdown['explanation'] as List : const [];
    return SectionCard(
      title: L.t(lang, 'scoreBreakdown'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ...comps.map((c) {
            final m = Map<String, dynamic>.from(c as Map);
            final available = m['available'] != false;
            final weight = dblOrNull(m['weight']);
            return ScoreBar(
              label: L.t(lang, compactKeyLabel('${m['key']}')),
              score: available ? dbl(m['score']) : 0,
              trailing: available
                  ? (weight != null ? 'w ${weight.toStringAsFixed(0)}' : null)
                  : L.t(lang, 'unavailable'),
            );
          }),
          if (explanation.isNotEmpty) ...[
            const SizedBox(height: 6),
            ...explanation.take(6).map(
                  (e) => Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text('• $e',
                        style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
                  ),
                ),
          ],
          const SizedBox(height: 4),
          Text(L.t(lang, 'scoreFormula'),
              style: const TextStyle(fontSize: 11, color: AppColors.muted)),
        ],
      ),
    );
  }
}

const TextStyle _miniStyle = TextStyle(fontSize: 11, color: AppColors.muted);
