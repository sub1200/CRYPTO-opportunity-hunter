import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';

class NotificationsScreen extends StatelessWidget {
  const NotificationsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final items = state.notifications;
    return Scaffold(
      appBar: AppBar(
        title: Text(L.t(lang, 'notifications')),
        actions: [
          if (items.isNotEmpty)
            IconButton(
              tooltip: L.t(lang, 'clear'),
              icon: const Icon(Icons.delete_outline),
              onPressed: state.clearNotifications,
            ),
        ],
      ),
      body: items.isEmpty
          ? EmptyState(icon: Icons.notifications_none, title: L.t(lang, 'noNotifications'))
          : ListView.separated(
              padding: const EdgeInsets.all(14),
              itemCount: items.length,
              separatorBuilder: (_, __) => const Divider(height: 1),
              itemBuilder: (context, i) {
                final n = items[i];
                return ListTile(
                  contentPadding: const EdgeInsets.symmetric(vertical: 4),
                  leading: const Icon(Icons.bolt, color: AppColors.accent),
                  title: Text(n.title, style: const TextStyle(fontWeight: FontWeight.w700)),
                  subtitle: Text(
                    '${n.body}\n${fmtTimeAgo(n.time, lang)}',
                    style: const TextStyle(fontSize: 11.5, color: AppColors.muted),
                  ),
                  isThreeLine: true,
                );
              },
            ),
    );
  }
}
