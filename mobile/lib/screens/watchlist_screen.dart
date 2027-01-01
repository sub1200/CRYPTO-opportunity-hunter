import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';
import 'coin_detail_screen.dart';
import 'signal_detail_screen.dart';

class WatchlistScreen extends StatelessWidget {
  const WatchlistScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final keys = state.prefs.watchlist;

    if (keys.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          SizedBox(
            height: 260,
            child: EmptyState(
              icon: Icons.star_border,
              title: L.t(lang, 'watchlist'),
              subtitle: L.t(lang, 'watchlistEmpty'),
            ),
          ),
        ],
      );
    }

    return ListView.separated(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
      itemCount: keys.length,
      separatorBuilder: (_, __) => const Divider(height: 1),
      itemBuilder: (context, i) => _WatchTile(keyString: keys[i]),
    );
  }
}

class _WatchTile extends StatelessWidget {
  final String keyString;
  const _WatchTile({required this.keyString});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final parts = keyString.split(':');
    final exchange = parts.isNotEmpty ? parts[0] : '';
    final marketType = parts.length > 1 ? parts[1] : '';
    final symbol = parts.length > 2 ? parts.sublist(2).join(':') : keyString;

    SignalModel? signal;
    for (final s in state.bundle?.signals ?? const <SignalModel>[]) {
      if (s.key == keyString) {
        signal = s;
        break;
      }
    }
    Opportunity? opp;
    for (final o in state.bundle?.opportunities ?? const <Opportunity>[]) {
      if (o.key == keyString) {
        opp = o;
        break;
      }
    }
    MarketRow? market;
    for (final m in state.bundle?.markets ?? const <MarketRow>[]) {
      if (m.key == keyString) {
        market = m;
        break;
      }
    }

    final score = signal?.score ?? opp?.score;
    final direction = signal?.direction ?? opp?.direction;
    final livePrice = state.livePriceFor(exchange, marketType, symbol);
    final price = livePrice ?? signal?.price ?? opp?.price ?? market?.price;

    return InkWell(
      onTap: () {
        if (signal != null) {
          Navigator.push(
            context,
            MaterialPageRoute(builder: (_) => SignalDetailScreen(signal: signal!)),
          );
        } else {
          Navigator.push(
            context,
            MaterialPageRoute(
              builder: (_) => CoinDetailScreen(
                symbol: symbol,
                exchange: exchange,
                marketType: marketType,
                opportunity: opp,
              ),
            ),
          );
        }
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Row(
          children: [
            if (score != null)
              Padding(
                padding: const EdgeInsets.only(right: 10),
                child: ScoreBadge(score: score, size: 38),
              ),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Flexible(
                        child: Text(symbol,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontWeight: FontWeight.w700)),
                      ),
                      const SizedBox(width: 6),
                      if (direction == 'LONG' || direction == 'SHORT')
                        Pill(direction!, color: directionColor(direction)),
                    ],
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '$exchange · $marketType · ${fmtPrice(price)}'
                    '${market != null ? ' · ${fmtSignedPct(market.change24h)}' : ''}'
                    '${livePrice != null ? ' · LIVE' : ''}',
                    style: const TextStyle(fontSize: 11.5, color: AppColors.muted),
                  ),
                ],
              ),
            ),
            IconButton(
              tooltip: L.t(lang, 'removeFromWatchlist'),
              icon: const Icon(Icons.star, color: AppColors.warn),
              onPressed: () => state.toggleWatchlist(keyString),
            ),
          ],
        ),
      ),
    );
  }
}
