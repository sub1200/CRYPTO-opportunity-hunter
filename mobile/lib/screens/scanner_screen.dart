import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';
import 'coin_detail_screen.dart';

class ScannerScreen extends StatefulWidget {
  const ScannerScreen({super.key});

  @override
  State<ScannerScreen> createState() => _ScannerScreenState();
}

class _ScannerScreenState extends State<ScannerScreen> {
  final TextEditingController _search = TextEditingController();
  bool _sortByChange = false;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final markets = state.bundle?.markets ?? const <MarketRow>[];
    final filter = state.prefs.exchangeFilter;
    final query = _search.text.trim().toUpperCase();

    var items = markets.where((m) {
      if (filter != null && filter.isNotEmpty && m.exchange != filter) return false;
      if (query.isNotEmpty && !m.symbol.toUpperCase().contains(query)) return false;
      return true;
    }).toList();

    items.sort((a, b) => _sortByChange
        ? b.change24h.compareTo(a.change24h)
        : b.quoteVolume24h.compareTo(a.quoteVolume24h));

    final exchanges = state.availableExchanges;

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 6),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _search,
                  textInputAction: TextInputAction.search,
                  onChanged: (_) => setState(() {}),
                  decoration: InputDecoration(
                    hintText: L.t(lang, 'search'),
                    prefixIcon: const Icon(Icons.search, size: 20),
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              IconButton(
                tooltip: L.t(lang, 'change24h'),
                icon: Icon(
                  _sortByChange ? Icons.trending_up : Icons.bar_chart,
                  color: _sortByChange ? AppColors.accent : AppColors.muted,
                ),
                onPressed: () => setState(() => _sortByChange = !_sortByChange),
              ),
            ],
          ),
        ),
        if (exchanges.length > 1)
          SizedBox(
            height: 38,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 14),
              children: [
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: GestureDetector(
                    onTap: () => state.setExchangeFilter(null),
                    child: Pill(
                      L.t(lang, 'allExchanges'),
                      color: filter == null ? AppColors.accent : AppColors.muted,
                      filled: filter == null,
                    ),
                  ),
                ),
                ...exchanges.map(
                  (ex) => Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: GestureDetector(
                      onTap: () => state.setExchangeFilter(ex),
                      child: Pill(
                        ex,
                        color: filter == ex ? AppColors.accent : AppColors.muted,
                        filled: filter == ex,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        Expanded(
          child: items.isEmpty
              ? ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  children: [
                    SizedBox(
                      height: 220,
                      child: EmptyState(icon: Icons.search, title: L.t(lang, 'noData')),
                    ),
                  ],
                )
              : ListView.separated(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.fromLTRB(14, 8, 14, 30),
                  itemCount: items.length,
                  separatorBuilder: (_, __) => const Divider(height: 1),
                  itemBuilder: (context, i) => _MarketTile(market: items[i]),
                ),
        ),
      ],
    );
  }
}

class _MarketTile extends StatelessWidget {
  final MarketRow market;
  const _MarketTile({required this.market});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final m = market;
    final livePrice = state.livePriceFor(m.exchange, m.marketType, m.symbol);
    return InkWell(
      onTap: () => Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => CoinDetailScreen(
            symbol: m.symbol,
            exchange: m.exchange,
            marketType: m.marketType,
          ),
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Row(
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(m.symbol, style: const TextStyle(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 2),
                  Text(
                    '${m.exchange} · ${m.marketType} · ${L.t(lang, 'volume24h')} ${fmtCompact(m.quoteVolume24h)}',
                    style: const TextStyle(fontSize: 11.5, color: AppColors.muted),
                  ),
                ],
              ),
            ),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(fmtPrice(livePrice ?? m.price),
                    style: const TextStyle(fontWeight: FontWeight.w600)),
                if (livePrice != null)
                  const Pill('LIVE', color: AppColors.bull, filled: true),
                Text(
                  fmtSignedPct(m.change24h),
                  style: TextStyle(
                    fontSize: 12,
                    color: m.change24h >= 0 ? AppColors.bull : AppColors.bear,
                  ),
                ),
              ],
            ),
            const SizedBox(width: 4),
            const Icon(Icons.chevron_right, color: AppColors.muted),
          ],
        ),
      ),
    );
  }
}
