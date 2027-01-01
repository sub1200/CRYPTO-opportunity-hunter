import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';
import '../widgets/opportunity_tile.dart';
import '../widgets/signal_card.dart';
import 'alert_settings_screen.dart';
import 'exchange_settings_screen.dart';
import 'history_screen.dart';
import 'performance_screen.dart';
import 'risk_management_screen.dart';
import 'watchlist_screen.dart';

class DashboardScreen extends StatelessWidget {
  const DashboardScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final bundle = state.bundle;

    if (bundle == null) {
      if (state.loading) return const Center(child: CircularProgressIndicator());
      return ErrorBox(
        message: state.error ?? L.t(lang, 'noData'),
        onRetry: () => state.refresh(),
      );
    }

    final opps = state.filteredOpportunities;
    final top = [...opps]..sort((a, b) => b.score.compareTo(a.score));
    final signals = state.filteredSignals;
    final strong = signals.where((s) => s.score >= 70).length;
    final longs = signals.where((s) => s.direction == 'LONG').length;
    final shorts = signals.where((s) => s.direction == 'SHORT').length;
    final avg = signals.isEmpty
        ? 0.0
        : signals.map((s) => s.score).reduce((a, b) => a + b) / signals.length;
    final cond = bundle.condition;
    final dataAge = state.lastUpdated == null
        ? null
        : DateTime.now().difference(state.lastUpdated!);
    final dataIsStale = dataAge == null || dataAge.inMinutes >= 30;

    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(14, 8, 14, 30),
      children: [
        SectionCard(
          title: L.t(lang, 'marketCondition'),
          trailing: cond.available
              ? Pill(cond.riskOff ? 'RISK-OFF' : cond.marketCondition.toUpperCase(),
                  color: cond.riskOff
                      ? AppColors.warn
                      : (cond.marketCondition == 'risk-on' ? AppColors.bull : AppColors.accent),
                  filled: true)
              : null,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (!cond.available)
                Text(L.t(lang, 'noData'),
                    style: const TextStyle(fontSize: 12, color: AppColors.muted))
              else ...[
                KvRow(L.t(lang, 'btcTrend'),
                    '${cond.btcTrend} · ${fmtSignedPct(cond.btcChange24h)} 24h',
                    valueColor: cond.btcTrend == 'bullish'
                        ? AppColors.bull
                        : (cond.btcTrend == 'bearish' ? AppColors.bear : AppColors.text)),
                KvRow(L.t(lang, 'btcTrend') + ' (1h)', fmtSignedPct(cond.btcChange1h)),
                KvRow(L.t(lang, 'volatility'), cond.volatilityRegime),
                if (cond.correlation != null)
                  KvRow('BTC ρ', cond.correlation!.toStringAsFixed(2)),
                if (cond.reasons.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  ...cond.reasons.take(3).map(
                        (r) => Padding(
                          padding: const EdgeInsets.only(bottom: 3),
                          child: Text('• $r',
                              style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
                        ),
                      ),
                ],
              ],
            ],
          ),
        ),
        SectionCard(
          title: L.t(lang, 'dataStatus'),
          child: Column(
            children: [
              if (dataIsStale)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Icon(Icons.warning_amber_rounded, color: AppColors.warn, size: 18),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          lang == 'ar'
                              ? 'تنبيه: بيانات السوق أقدم من 30 دقيقة أو لا يتوفر وقت فحص موثوق. تحديث الشاشة لا يشغّل فحصاً جديداً.'
                              : 'Warning: market data is over 30 minutes old or has no verified scan time. Refreshing this screen does not start a new market scan.',
                          style: const TextStyle(fontSize: 11.5, color: AppColors.warn),
                        ),
                      ),
                    ],
                  ),
                ),
              KvRow(L.t(lang, 'lastUpdated'), fmtTimeAgo(state.lastUpdated, lang)),
              KvRow(
                L.t(lang, 'lastScan'),
                '${fmtDateTime((bundle.scan['finished_at'] ?? '').toString())} · ${bundle.scan['status'] ?? '—'}',
              ),
              KvRow(
                L.t(lang, 'symbolsScanned'),
                '${bundle.scan['symbols_scanned'] ?? bundle.markets.length} · ${bundle.scan['duration_sec'] ?? 0}s',
              ),
              KvRow(
                L.t(lang, 'source'),
                state.prefs.dataSource == 'api'
                    ? state.prefs.apiBaseUrl
                    : L.t(lang, 'githubArtifacts'),
              ),
              if (bundle.scan['errors'] is List && (bundle.scan['errors'] as List).isNotEmpty)
                KvRow('Errors', '${(bundle.scan['errors'] as List).length}',
                    valueColor: AppColors.warn),
            ],
          ),
        ),
        SectionCard(
          title: L.t(lang, 'strongestOpportunities'),
          child: top.isEmpty
              ? EmptyState(icon: Icons.bolt, title: L.t(lang, 'noOpportunities'))
              : Column(
                  children: top.take(5).map((o) => OpportunityTile(opportunity: o)).toList(),
                ),
        ),
        SectionCard(
          title: L.t(lang, 'activeSignals'),
          child: signals.isEmpty
              ? EmptyState(icon: Icons.notifications_none, title: L.t(lang, 'noSignals'))
              : Column(
                  children: signals.take(6).map((s) => SignalCard(signal: s)).toList(),
                ),
        ),
        SectionCard(
          title: L.t(lang, 'signalQuality'),
          child: Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              Pill('${L.t(lang, 'activeSignals')}: ${signals.length}',
                  color: AppColors.accent, filled: true),
              Pill('LONG $longs', color: AppColors.bull, filled: true),
              Pill('SHORT $shorts', color: AppColors.bear, filled: true),
              Pill('≥70: $strong', color: AppColors.bull),
              Pill('avg ${avg.toStringAsFixed(1)}', color: AppColors.accent),
              if (signals.isNotEmpty) Pill(signals.first.category, color: AppColors.muted),
            ],
          ),
        ),
        SectionCard(
          title: L.t(lang, 'quickAccess'),
          child: GridView.count(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            crossAxisCount: 3,
            childAspectRatio: 1.05,
            mainAxisSpacing: 8,
            crossAxisSpacing: 8,
            children: [
              _QuickTile(
                icon: Icons.star_border,
                label: L.t(lang, 'watchlist'),
                onTap: () => _push(context, const WatchlistScreen()),
              ),
              _QuickTile(
                icon: Icons.history,
                label: L.t(lang, 'history'),
                onTap: () => _push(context, const HistoryScreen()),
              ),
              _QuickTile(
                icon: Icons.insights,
                label: L.t(lang, 'performance'),
                onTap: () => _push(context, const PerformanceScreen()),
              ),
              _QuickTile(
                icon: Icons.shield_outlined,
                label: L.t(lang, 'risk'),
                onTap: () => _push(context, const RiskManagementScreen()),
              ),
              _QuickTile(
                icon: Icons.notifications_active_outlined,
                label: L.t(lang, 'alerts'),
                onTap: () => _push(context, const AlertSettingsScreen()),
              ),
              _QuickTile(
                icon: Icons.currency_bitcoin,
                label: L.t(lang, 'exchanges'),
                onTap: () => _push(context, const ExchangeSettingsScreen()),
              ),
            ],
          ),
        ),
        SectionCard(
          title: L.t(lang, 'about'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(L.t(lang, 'disclaimer'),
                  style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
              const SizedBox(height: 6),
              ...bundle.limitations.map(
                (l) => Padding(
                  padding: const EdgeInsets.only(bottom: 3),
                  child: Text('• $l', style: const TextStyle(fontSize: 11, color: AppColors.muted)),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  void _push(BuildContext context, Widget page) {
    Navigator.push(context, MaterialPageRoute(builder: (_) => page));
  }
}

class _QuickTile extends StatelessWidget {
  final IconData icon;
  final String label;
  final VoidCallback onTap;

  const _QuickTile({required this.icon, required this.label, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: onTap,
      child: Container(
        padding: const EdgeInsets.all(8),
        decoration: BoxDecoration(
          color: AppColors.cardAlt.withOpacity(0.6),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: AppColors.border),
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(icon, color: AppColors.accent, size: 22),
            const SizedBox(height: 6),
            Text(
              label,
              textAlign: TextAlign.center,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 11),
            ),
          ],
        ),
      ),
    );
  }
}
