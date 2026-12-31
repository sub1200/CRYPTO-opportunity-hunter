import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';

class AlertSettingsScreen extends StatelessWidget {
  const AlertSettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;

    return Scaffold(
      appBar: AppBar(title: Text(L.t(lang, 'alerts'))),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
        children: [
          SectionCard(
            child: Column(
              children: [
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(L.t(lang, 'alertsEnabled')),
                  value: state.prefs.alertsEnabled,
                  activeColor: AppColors.accent,
                  onChanged: state.setAlertsEnabled,
                ),
                SwitchListTile(
                  contentPadding: EdgeInsets.zero,
                  title: Text(L.t(lang, 'alertOnEvents')),
                  value: state.prefs.alertOnEvents,
                  activeColor: AppColors.accent,
                  onChanged: state.setAlertOnEvents,
                ),
                const SizedBox(height: 6),
                Row(
                  children: [
                    Expanded(child: Text(L.t(lang, 'minAlertScore'))),
                    Text(state.prefs.minAlertScore.toStringAsFixed(0),
                        style: const TextStyle(
                            color: AppColors.accent, fontWeight: FontWeight.w700)),
                  ],
                ),
                Slider(
                  value: state.prefs.minAlertScore.clamp(60.0, 95.0),
                  min: 60,
                  max: 95,
                  divisions: 35,
                  activeColor: AppColors.accent,
                  label: state.prefs.minAlertScore.toStringAsFixed(0),
                  onChanged: state.setMinAlertScore,
                ),
              ],
            ),
          ),
          SectionCard(
            title: L.t(lang, 'notifications'),
            trailing: state.notifications.isEmpty
                ? null
                : TextButton(
                    onPressed: state.clearNotifications,
                    child: Text(L.t(lang, 'clear')),
                  ),
            child: state.notifications.isEmpty
                ? Padding(
                    padding: const EdgeInsets.symmetric(vertical: 12),
                    child: Text(L.t(lang, 'noNotifications'),
                        style: const TextStyle(fontSize: 12, color: AppColors.muted)),
                  )
                : Column(
                    children: state.notifications.take(10).map((n) {
                      return Padding(
                        padding: const EdgeInsets.only(bottom: 10),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Icon(Icons.bolt, size: 18, color: AppColors.accent),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(n.title,
                                      style: const TextStyle(
                                          fontSize: 13, fontWeight: FontWeight.w600)),
                                  Text('${n.body} · ${fmtTimeAgo(n.time, lang)}',
                                      style: const TextStyle(
                                          fontSize: 11, color: AppColors.muted)),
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
            child: Text(L.t(lang, 'rescanHint'),
                style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
          ),
        ],
      ),
    );
  }
}
