import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../screens/coin_detail_screen.dart';
import '../state/app_state.dart';
import 'common.dart';

class OpportunityTile extends StatelessWidget {
  final Opportunity opportunity;
  const OpportunityTile({super.key, required this.opportunity});

  @override
  Widget build(BuildContext context) {
    final o = opportunity;
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final livePrice = state.livePriceFor(o.exchange, o.marketType, o.symbol);
    return InkWell(
      onTap: () => Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => CoinDetailScreen(
            symbol: o.symbol,
            exchange: o.exchange,
            marketType: o.marketType,
            opportunity: o,
          ),
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(
          children: [
            ScoreBadge(score: o.score),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Flexible(
                        child: Text(o.symbol,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontWeight: FontWeight.w700)),
                      ),
                      const SizedBox(width: 6),
                      if (o.direction == 'LONG' || o.direction == 'SHORT')
                        Pill(o.direction, color: directionColor(o.direction)),
                    ],
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${o.exchange} · ${o.marketType} · ${L.t(lang, 'score')} ${o.score.toStringAsFixed(1)}',
                    style: const TextStyle(fontSize: 11.5, color: AppColors.muted),
                  ),
                  Row(
                    children: [
                      Text(
                        '${fmtPrice(livePrice ?? o.price)} · ${o.category} · ${L.t(lang, 'confidence')} ${o.confidence.toStringAsFixed(0)}',
                        style: const TextStyle(fontSize: 11.5, color: AppColors.muted),
                      ),
                      if (livePrice != null) ...[
                        const SizedBox(width: 6),
                        const Pill('LIVE', color: AppColors.bull, filled: true),
                      ],
                    ],
                  ),
                ],
              ),
            ),
            const Icon(Icons.chevron_right, color: AppColors.muted),
          ],
        ),
      ),
    );
  }
}
