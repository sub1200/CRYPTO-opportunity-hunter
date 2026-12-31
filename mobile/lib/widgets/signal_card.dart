import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../screens/signal_detail_screen.dart';
import '../state/app_state.dart';
import 'common.dart';

class SignalCard extends StatelessWidget {
  final SignalModel signal;
  const SignalCard({super.key, required this.signal});

  @override
  Widget build(BuildContext context) {
    final lang = context.select<AppState, String>((s) => s.prefs.language);
    final s = signal;
    final dirColor = directionColor(s.direction);
    return InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: () => Navigator.push(
        context,
        MaterialPageRoute(builder: (_) => SignalDetailScreen(signal: s)),
      ),
      child: Container(
        margin: const EdgeInsets.only(bottom: 10),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: AppColors.cardAlt.withOpacity(0.55),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: AppColors.border),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Pill(s.direction, color: dirColor, filled: true),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(s.symbol,
                      style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 14)),
                ),
                ScoreBadge(score: s.score, size: 38),
              ],
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text('${s.exchange} · ${s.marketType}',
                    style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
                Pill(s.state, color: AppColors.accent),
                Pill(s.status, color: statusColor(s.status)),
              ],
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 12,
              runSpacing: 4,
              children: [
                _kv(lang, 'entryZone',
                    '${fmtPrice(s.plan.entryLow)}–${fmtPrice(s.plan.entryHigh)}'),
                _kv(lang, 'stopLoss', fmtPrice(s.plan.stopLoss), color: AppColors.bear),
                _kv(lang, 'takeProfit',
                    '${fmtPrice(s.plan.tp1)} / ${fmtPrice(s.plan.tp2)} / ${fmtPrice(s.plan.tp3)}',
                    color: AppColors.bull),
                _kv(lang, 'rr', fmtNum(s.plan.riskReward, digits: 2)),
                _kv(lang, 'score', '${s.score.toStringAsFixed(1)} · ${s.category}'),
              ],
            ),
            if (s.timeframesSupported.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 6,
                runSpacing: 4,
                children: s.timeframesSupported
                    .map((tf) => Pill(tf, color: AppColors.muted))
                    .toList(),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _kv(String lang, String label, String value, {Color? color}) {
    return RichText(
      text: TextSpan(
        children: [
          TextSpan(
            text: '${L.t(lang, label)}: ',
            style: const TextStyle(fontSize: 11.5, color: AppColors.muted),
          ),
          TextSpan(
            text: value,
            style: TextStyle(
              fontSize: 11.5,
              color: color ?? AppColors.text,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}
