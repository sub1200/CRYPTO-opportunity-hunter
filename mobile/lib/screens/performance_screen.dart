import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';
import '../widgets/line_chart.dart';

class PerformanceScreen extends StatelessWidget {
  const PerformanceScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final perf = state.bundle?.performance ?? const <String, dynamic>{};
    final paper = perf['paper'] is Map
        ? Map<String, dynamic>.from(perf['paper'] as Map)
        : <String, dynamic>{};
    final btRaw = perf['backtest'];
    final btMap = btRaw is Map ? Map<String, dynamic>.from(btRaw) : <String, dynamic>{};
    final metrics = btMap['metrics'] is Map
        ? Map<String, dynamic>.from(btMap['metrics'] as Map)
        : (btMap.containsKey('sample_size') ? btMap : <String, dynamic>{});
    final wf = btMap['walk_forward'] is Map
        ? Map<String, dynamic>.from(btMap['walk_forward'] as Map)
        : <String, dynamic>{};
    final equity = btMap['equity_curve'] is List
        ? (btMap['equity_curve'] as List).map((e) => dbl(e)).toList()
        : <double>[];

    String pct(dynamic v) {
      final d = dblOrNull(v);
      return d == null ? '—' : '${(d * 100).toStringAsFixed(1)}%';
    }

    String numFmt(dynamic v, {int digits = 2}) {
      final d = dblOrNull(v);
      return d == null ? '—' : d.toStringAsFixed(digits);
    }

    return Scaffold(
      appBar: AppBar(title: Text(L.t(lang, 'performance'))),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
        children: [
          SectionCard(
            title: L.t(lang, 'paperStats'),
            child: Column(
              children: [
                KvRow(L.t(lang, 'trades'), '${paper['total_trades'] ?? 0}'),
                KvRow('Open', '${paper['open_trades'] ?? 0}'),
                KvRow('Closed', '${paper['closed_trades'] ?? 0}'),
                KvRow(L.t(lang, 'winRate'), pct(paper['win_rate'])),
                KvRow(L.t(lang, 'avgReturn'),
                    paper['average_pnl_pct'] != null
                        ? '${dbl(paper['average_pnl_pct']).toStringAsFixed(2)}%'
                        : '—'),
                KvRow(L.t(lang, 'profitFactor'),
                    numFmt(paper['profit_factor'], digits: 3)),
                KvRow(L.t(lang, 'expectancy'),
                    paper['expectancy_pct'] != null
                        ? '${dbl(paper['expectancy_pct']).toStringAsFixed(2)}%'
                        : '—'),
                KvRow(L.t(lang, 'maxDrawdown'),
                    paper['max_drawdown_pct'] != null
                        ? '${dbl(paper['max_drawdown_pct']).toStringAsFixed(2)}%'
                        : '—'),
                if (paper['sample_adequate'] == false)
                  Padding(
                    padding: const EdgeInsets.only(top: 6),
                    child: Text(L.t(lang, 'sampleWarning'),
                        style: const TextStyle(fontSize: 11.5, color: AppColors.warn)),
                  ),
                const SizedBox(height: 6),
                Text(L.t(lang, 'paperNote'),
                    style: const TextStyle(fontSize: 11, color: AppColors.muted)),
              ],
            ),
          ),
          SectionCard(
            title: L.t(lang, 'backtest'),
            child: metrics.isEmpty
                ? Text(L.t(lang, 'noData'),
                    style: const TextStyle(fontSize: 12, color: AppColors.muted))
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (btMap['symbol'] != null)
                        Text(
                          '${btMap['symbol']} · ${btMap['timeframe'] ?? ''} · ${btMap['exchange'] ?? ''}',
                          style: const TextStyle(fontSize: 12, color: AppColors.muted),
                        ),
                      const SizedBox(height: 6),
                      KvRow(L.t(lang, 'sampleSize'),
                          '${metrics['sample_size'] ?? 0}'),
                      KvRow(L.t(lang, 'winRate'), pct(metrics['win_rate'])),
                      KvRow(L.t(lang, 'profitFactor'),
                          numFmt(metrics['profit_factor'], digits: 3)),
                      KvRow(L.t(lang, 'expectancy'),
                          numFmt(metrics['expectancy'], digits: 3)),
                      KvRow(L.t(lang, 'avgReturn'),
                          metrics['average_return_pct'] != null
                              ? '${dbl(metrics['average_return_pct']).toStringAsFixed(2)}%'
                              : '—'),
                      KvRow(L.t(lang, 'maxDrawdown'),
                          metrics['max_drawdown_pct'] != null
                              ? '${dbl(metrics['max_drawdown_pct']).toStringAsFixed(2)}%'
                              : '—'),
                      KvRow(L.t(lang, 'totalReturn'),
                          metrics['total_return_pct'] != null
                              ? '${dbl(metrics['total_return_pct']).toStringAsFixed(2)}%'
                              : '—'),
                      if (metrics['sample_adequate'] == false)
                        Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Text(L.t(lang, 'sampleWarning'),
                              style: const TextStyle(fontSize: 11.5, color: AppColors.warn)),
                        ),
                      if (equity.length > 1) ...[
                        const SizedBox(height: 10),
                        LineChart(values: equity),
                      ],
                      const SizedBox(height: 6),
                      Text(L.t(lang, 'backtestNote'),
                          style: const TextStyle(fontSize: 11, color: AppColors.muted)),
                    ],
                  ),
          ),
          if (wf.isNotEmpty)
            SectionCard(
              title: L.t(lang, 'walkForward'),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (wf['folds'] is List)
                    ...(wf['folds'] as List).map((f) {
                      final m = Map<String, dynamic>.from(f as Map);
                      final oos = m['out_of_sample'] is Map
                          ? Map<String, dynamic>.from(m['out_of_sample'] as Map)
                          : <String, dynamic>{};
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(
                          'fold ${m['fold']}: min_score ${m['chosen_min_score']} · '
                          'OOS trades ${oos['sample_size'] ?? 0} · win ${pct(oos['win_rate'])} · '
                          'expectancy ${numFmt(oos['expectancy'], digits: 3)}',
                          style: const TextStyle(fontSize: 12),
                        ),
                      );
                    }),
                  if (wf['out_of_sample'] is Map)
                    Text(
                      'Total OOS trades: ${(wf['out_of_sample'] as Map)['sample_size'] ?? 0} · '
                      'win ${pct((wf['out_of_sample'] as Map)['win_rate'])} · '
                      'PF ${numFmt((wf['out_of_sample'] as Map)['profit_factor'], digits: 3)}',
                      style: const TextStyle(fontSize: 12, color: AppColors.muted),
                    ),
                ],
              ),
            ),
          SectionCard(
            child: Text(L.t(lang, 'winRateNote'),
                style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
          ),
        ],
      ),
    );
  }
}
