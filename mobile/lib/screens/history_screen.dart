import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';
import 'signal_detail_screen.dart';

class HistoryScreen extends StatelessWidget {
  const HistoryScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final items = state.bundle?.history ?? const <SignalModel>[];

    return Scaffold(
      appBar: AppBar(title: Text(L.t(lang, 'signalHistory'))),
      body: items.isEmpty
          ? EmptyState(icon: Icons.history, title: L.t(lang, 'noHistory'))
          : ListView.separated(
              padding: const EdgeInsets.all(14),
              itemCount: items.length,
              separatorBuilder: (_, __) => const Divider(height: 1),
              itemBuilder: (context, i) {
                final s = items[i];
                return ListTile(
                  contentPadding: const EdgeInsets.symmetric(vertical: 6),
                  leading: ScoreBadge(score: s.score, size: 38),
                  title: Row(
                    children: [
                      Pill(s.direction, color: directionColor(s.direction), filled: true),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(s.symbol,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontWeight: FontWeight.w700)),
                      ),
                    ],
                  ),
                  subtitle: Text(
                    '${s.exchange} · ${s.state} · ${fmtDateTime(s.createdAt)}',
                    style: const TextStyle(fontSize: 11.5, color: AppColors.muted),
                  ),
                  trailing: Pill(s.status, color: statusColor(s.status), filled: true),
                  onTap: () => Navigator.push(
                    context,
                    MaterialPageRoute(builder: (_) => SignalDetailScreen(signal: s)),
                  ),
                );
              },
            ),
    );
  }
}
