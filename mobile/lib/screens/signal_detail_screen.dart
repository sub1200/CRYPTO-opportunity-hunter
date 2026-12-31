import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';

class SignalDetailScreen extends StatefulWidget {
  final SignalModel signal;
  const SignalDetailScreen({super.key, required this.signal});

  @override
  State<SignalDetailScreen> createState() => _SignalDetailScreenState();
}

class _SignalDetailScreenState extends State<SignalDetailScreen> {
  Future<SignalModel>? _future;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _future ??= context.read<AppState>().fullSignal(widget.signal);
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final watched = state.isWatched(widget.signal.key);

    return Scaffold(
      appBar: AppBar(
        title: Text(widget.signal.symbol),
        actions: [
          IconButton(
            tooltip: watched ? L.t(lang, 'removeFromWatchlist') : L.t(lang, 'addToWatchlist'),
            icon: Icon(watched ? Icons.star : Icons.star_border, color: AppColors.warn),
            onPressed: () => state.toggleWatchlist(widget.signal.key),
          ),
        ],
      ),
      body: FutureBuilder<SignalModel>(
        future: _future,
        builder: (context, snap) {
          final s = snap.data ?? widget.signal;
          return ListView(
            padding: const EdgeInsets.fromLTRB(14, 8, 14, 30),
            children: [
              _headerCard(s, lang),
              _planCard(s, lang),
              if (s.timeframesSupported.isNotEmpty || s.timeframeBias.isNotEmpty)
                _timeframesCard(s, lang),
              _bullets(lang, 'reasons', s.reasonsForSignal, AppColors.bull),
              _bullets(lang, 'mayFail', s.reasonsMayFail, AppColors.warn),
              _bullets(lang, 'invalidation', s.invalidationConditions, AppColors.bear),
              if (s.scoreBreakdown.isNotEmpty) _breakdownCard(s.scoreBreakdown, lang),
              if (s.btcCondition.isNotEmpty && s.btcCondition['available'] == true)
                _btcCard(s.btcCondition, lang),
              if (s.newsItems.isNotEmpty) _newsCard(s.newsItems, lang),
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(L.t(lang, 'disclaimer'),
                    style: const TextStyle(fontSize: 11, color: AppColors.muted)),
              ),
            ],
          );
        },
      ),
    );
  }

  Widget _headerCard(SignalModel s, String lang) {
    return SectionCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Pill(s.direction, color: directionColor(s.direction), filled: true),
              const SizedBox(width: 8),
              Expanded(
                child: Text(s.symbol,
                    style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
              ),
              ScoreBadge(score: s.score, size: 52),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              Pill(s.exchange, color: AppColors.muted),
              Pill(s.marketType, color: AppColors.muted),
              Pill(s.state, color: AppColors.accent, filled: true),
              Pill(s.status, color: statusColor(s.status), filled: true),
              Pill(s.category, color: scoreColor(s.score), filled: true),
            ],
          ),
          const SizedBox(height: 8),
          KvRow(L.t(lang, 'opportunityScoreLabel'), '${s.score.toStringAsFixed(1)} / 100'),
          KvRow(L.t(lang, 'confidence'), '${s.confidence.toStringAsFixed(1)} / 100'),
          KvRow(L.t(lang, 'price'), fmtPrice(s.price)),
          KvRow(L.t(lang, 'created'), fmtDateTime(s.createdAt)),
          if (s.dataFreshnessSec != null)
            KvRow(L.t(lang, 'dataFreshness'), '${s.dataFreshnessSec}s'),
          KvRow(L.t(lang, 'signalId'), s.id),
        ],
      ),
    );
  }

  Widget _planCard(SignalModel s, String lang) {
    final p = s.plan;
    return SectionCard(
      title: L.t(lang, 'tradePlan'),
      child: Column(
        children: [
          KvRow(L.t(lang, 'entryZone'),
              '${fmtPrice(p.entryLow)} – ${fmtPrice(p.entryHigh)}',
              valueColor: AppColors.accent),
          KvRow(L.t(lang, 'stopLoss'), fmtPrice(p.stopLoss), valueColor: AppColors.bear),
          KvRow('TP1', fmtPrice(p.tp1), valueColor: AppColors.bull),
          KvRow('TP2', fmtPrice(p.tp2), valueColor: AppColors.bull),
          KvRow('TP3', fmtPrice(p.tp3), valueColor: AppColors.bull),
          KvRow(L.t(lang, 'rr'), fmtNum(p.riskReward, digits: 2)),
          KvRow(L.t(lang, 'atr'), fmtPrice(p.atr)),
          if (p.riskPct > 0) KvRow(L.t(lang, 'riskPctLabel'), '${p.riskPct.toStringAsFixed(2)}%'),
          KvRow(L.t(lang, 'holdingPeriod'), s.holdingPeriod),
        ],
      ),
    );
  }

  Widget _timeframesCard(SignalModel s, String lang) {
    return SectionCard(
      title: L.t(lang, 'timeframes'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (s.timeframesSupported.isNotEmpty)
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: s.timeframesSupported
                  .map((tf) => Pill(tf, color: AppColors.bull, filled: true))
                  .toList(),
            ),
          if (s.timeframeBias.isNotEmpty) ...[
            const SizedBox(height: 8),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: s.timeframeBias.entries.map((e) {
                final v = '${e.value}';
                final color = v == 'bullish'
                    ? AppColors.bull
                    : (v == 'bearish' ? AppColors.bear : AppColors.muted);
                return Pill('${e.key}: $v', color: color);
              }).toList(),
            ),
          ],
        ],
      ),
    );
  }

  Widget _bullets(String lang, String titleKey, List<String> items, Color color) {
    if (items.isEmpty) return const SizedBox.shrink();
    return SectionCard(
      title: L.t(lang, titleKey),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: items
            .map(
              (r) => Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(top: 5, right: 8),
                      child: Container(
                        width: 5,
                        height: 5,
                        decoration: BoxDecoration(color: color, shape: BoxShape.circle),
                      ),
                    ),
                    Expanded(
                      child: Text(r, style: const TextStyle(fontSize: 12.5, height: 1.35)),
                    ),
                  ],
                ),
              ),
            )
            .toList(),
      ),
    );
  }

  Widget _breakdownCard(Map<String, dynamic> breakdown, String lang) {
    final comps = breakdown['components'] is List ? breakdown['components'] as List : const [];
    final explanation = breakdown['explanation'] is List ? breakdown['explanation'] as List : const [];
    return SectionCard(
      title: L.t(lang, 'scoreBreakdown'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ...comps.map((c) {
            final m = Map<String, dynamic>.from(c as Map);
            final key = '${m['key']}';
            final available = m['available'] != false;
            final score = dbl(m['score']);
            final weight = dblOrNull(m['weight']);
            return ScoreBar(
              label: L.t(lang, compactKeyLabel(key)),
              score: available ? score : 0,
              trailing: available
                  ? (weight != null ? 'w ${weight.toStringAsFixed(0)}' : null)
                  : L.t(lang, 'unavailable'),
            );
          }),
          const SizedBox(height: 6),
          if (explanation.isNotEmpty)
            ...explanation.take(8).map(
                  (e) => Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text('• $e',
                        style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
                  ),
                ),
          const SizedBox(height: 4),
          Text(L.t(lang, 'scoreFormula'),
              style: const TextStyle(fontSize: 11, color: AppColors.muted)),
        ],
      ),
    );
  }

  Widget _btcCard(Map<String, dynamic> btc, String lang) {
    return SectionCard(
      title: L.t(lang, 'btcCondition'),
      child: Column(
        children: [
          KvRow(L.t(lang, 'marketCondition'), '${btc['market_condition'] ?? '—'}'),
          KvRow(L.t(lang, 'btcTrend'), '${btc['btc_trend'] ?? '—'}'),
          KvRow('1h', fmtSignedPct(dblOrNull(btc['btc_change_1h_pct']))),
          KvRow('24h', fmtSignedPct(dblOrNull(btc['btc_change_24h_pct']))),
          KvRow(L.t(lang, 'volatility'), '${btc['volatility_regime'] ?? '—'}'),
          KvRow(L.t(lang, 'riskOff'), btc['risk_off'] == true ? 'yes' : 'no'),
        ],
      ),
    );
  }

  Widget _newsCard(List<Map<String, dynamic>> items, String lang) {
    return SectionCard(
      title: L.t(lang, 'news'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: items.take(6).map((n) {
          return Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${n['title'] ?? ''}',
                    style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
                const SizedBox(height: 3),
                Text(
                  '${n['source'] ?? ''} · ${n['classification'] ?? 'unverified'}',
                  style: const TextStyle(fontSize: 11, color: AppColors.muted),
                ),
              ],
            ),
          );
        }).toList(),
      ),
    );
  }
}
