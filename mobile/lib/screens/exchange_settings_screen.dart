import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';

class ExchangeSettingsScreen extends StatelessWidget {
  const ExchangeSettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final markets = state.bundle?.markets ?? const <MarketRow>[];
    final filter = state.prefs.exchangeFilter;
    final exchanges = state.availableExchanges;

    final stats = <String, Map<String, dynamic>>{};
    for (final m in markets) {
      final s = stats.putIfAbsent(m.exchange, () => {'count': 0, 'volume': 0.0, 'types': <String>{}});
      s['count'] = (s['count'] as int) + 1;
      s['volume'] = (s['volume'] as double) + m.quoteVolume24h;
      (s['types'] as Set<String>).add(m.marketType);
    }

    return Scaffold(
      appBar: AppBar(title: Text(L.t(lang, 'exchanges'))),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
        children: [
          SectionCard(
            title: L.t(lang, 'filterExchange'),
            child: Column(
              children: [
                _ExchangeOption(
                  label: L.t(lang, 'allExchanges'),
                  selected: filter == null,
                  onTap: () => state.setExchangeFilter(null),
                ),
                ...exchanges.map(
                  (ex) => _ExchangeOption(
                    label: ex,
                    selected: filter == ex,
                    onTap: () => state.setExchangeFilter(ex),
                  ),
                ),
              ],
            ),
          ),
          SectionCard(
            title: L.t(lang, 'exchanges'),
            child: exchanges.isEmpty
                ? Text(L.t(lang, 'noData'),
                    style: const TextStyle(fontSize: 12, color: AppColors.muted))
                : Column(
                    children: exchanges.map((ex) {
                      final s = stats[ex]!;
                      final types = (s['types'] as Set<String>).join(', ');
                      return Padding(
                        padding: const EdgeInsets.symmetric(vertical: 8),
                        child: Row(
                          children: [
                            const Icon(Icons.currency_bitcoin, color: AppColors.accent),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(ex.toUpperCase(),
                                      style: const TextStyle(fontWeight: FontWeight.w700)),
                                  Text(
                                    '$types · ${s['count']} ${L.t(lang, 'symbol')} · ${L.t(lang, 'volume24h')} ${fmtCompact(s['volume'] as double)}',
                                    style: const TextStyle(
                                        fontSize: 11.5, color: AppColors.muted),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      );
                    }).toList(),
                  ),
          ),
          SectionCard(
            child: Text(
              'Engine config (server side): HUNTER_EXCHANGES / HUNTER_MARKET_TYPES. '
              'Public market data only — the app never uses exchange trading keys.',
              style: const TextStyle(fontSize: 11.5, color: AppColors.muted, height: 1.4),
            ),
          ),
        ],
      ),
    );
  }
}

class _ExchangeOption extends StatelessWidget {
  final String label;
  final bool selected;
  final VoidCallback onTap;

  const _ExchangeOption({required this.label, required this.selected, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return ListTile(
      contentPadding: EdgeInsets.zero,
      dense: true,
      leading: Icon(
        selected ? Icons.radio_button_checked : Icons.radio_button_unchecked,
        color: selected ? AppColors.accent : AppColors.muted,
      ),
      title: Text(label),
      onTap: onTap,
    );
  }
}
