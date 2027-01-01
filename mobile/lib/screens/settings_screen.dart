import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/config.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';
import 'alert_settings_screen.dart';
import 'exchange_settings_screen.dart';
import 'history_screen.dart';
import 'performance_screen.dart';
import 'risk_management_screen.dart';
import 'vst_demo_screen.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late TextEditingController _apiUrl;
  late TextEditingController _artifactsUrl;
  late TextEditingController _refresh;

  @override
  void initState() {
    super.initState();
    final prefs = context.read<AppState>().prefs;
    _apiUrl = TextEditingController(text: prefs.apiBaseUrl);
    _artifactsUrl = TextEditingController(text: prefs.artifactsBaseUrl);
    _refresh = TextEditingController(text: '${prefs.refreshSeconds}');
  }

  @override
  void dispose() {
    _apiUrl.dispose();
    _artifactsUrl.dispose();
    _refresh.dispose();
    super.dispose();
  }

  void _toast(AppState state) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(L.t(state.prefs.language, 'settingsSaved'))),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final dataSource = state.prefs.dataSource;

    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
      children: [
        SectionCard(
          title: L.t(lang, 'language'),
          child: Column(
            children: [
              _RadioRow(
                label: 'English',
                selected: lang == 'en',
                onTap: () => state.setLanguage('en'),
              ),
              _RadioRow(
                label: 'العربية',
                selected: lang == 'ar',
                onTap: () => state.setLanguage('ar'),
              ),
            ],
          ),
        ),
        SectionCard(
          title: L.t(lang, 'dataSource'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _RadioRow(
                label: L.t(lang, 'githubArtifacts'),
                subtitle: AppConfig.defaultArtifactsBase,
                selected: dataSource == 'github',
                onTap: () => state.setDataSource('github'),
              ),
              _RadioRow(
                label: L.t(lang, 'apiServer'),
                subtitle: state.prefs.apiBaseUrl,
                selected: dataSource == 'api',
                onTap: () => state.setDataSource('api'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _apiUrl,
                decoration: InputDecoration(labelText: L.t(lang, 'serverUrl')),
              ),
              const SizedBox(height: 8),
              TextField(
                controller: _artifactsUrl,
                decoration: InputDecoration(labelText: L.t(lang, 'artifactsUrl')),
              ),
              const SizedBox(height: 8),
              Align(
                alignment: Alignment.centerRight,
                child: FilledButton(
                  onPressed: () {
                    state.setApiBaseUrl(_apiUrl.text.trim());
                    state.setArtifactsBaseUrl(_artifactsUrl.text.trim());
                    _toast(state);
                  },
                  child: Text(L.t(lang, 'save')),
                ),
              ),
            ],
          ),
        ),
        SectionCard(
          title: lang == 'ar' ? 'بيانات السوق المباشرة' : 'Live market data',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: Text(lang == 'ar' ? 'تفعيل بث BingX المباشر' : 'Enable BingX live stream'),
                subtitle: Text(
                  state.liveError != null
                      ? (lang == 'ar' ? 'خطأ اتصال: ${state.liveError}' : 'Connection error: ${state.liveError}')
                      : state.liveConnected
                          ? (lang == 'ar' ? 'متصل · ${state.liveUpdateCount} تحديث' : 'Connected · ${state.liveUpdateCount} updates')
                          : state.prefs.liveMarketEnabled
                              ? (lang == 'ar' ? 'جارٍ الاتصال أو إعادة المحاولة' : 'Connecting or reconnecting')
                              : (lang == 'ar' ? 'متوقف' : 'Off'),
                ),
                value: state.prefs.liveMarketEnabled,
                onChanged: (value) => state.setLiveMarketEnabled(value),
              ),
              Text(
                lang == 'ar'
                    ? 'يتطلب خادماً يعمل ويتيح WebSocket على عنوان API أعلاه. ملفات GitHub وحدها لا توفر بثاً مباشراً.'
                    : 'Requires a running API server with WebSocket enabled at the API URL above. GitHub artifacts alone do not provide live streaming.',
                style: const TextStyle(fontSize: 11.5, color: AppColors.muted, height: 1.4),
              ),
              if (state.livePrices.isNotEmpty) ...[
                const SizedBox(height: 10),
                Text(lang == 'ar' ? 'آخر الأسعار المستلمة' : 'Latest received prices',
                    style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12)),
                const SizedBox(height: 4),
                ...state.livePrices.entries.take(8).map(
                  (entry) => Padding(
                    padding: const EdgeInsets.symmetric(vertical: 3),
                    child: Row(
                      children: [
                        Expanded(child: Text(entry.key, style: const TextStyle(fontSize: 12))),
                        Text(entry.value, style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700)),
                      ],
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
        SectionCard(
          title: L.t(lang, 'refreshInterval'),
          child: Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _refresh,
                  keyboardType: TextInputType.number,
                  decoration: InputDecoration(labelText: L.t(lang, 'refreshInterval')),
                ),
              ),
              const SizedBox(width: 10),
              FilledButton(
                onPressed: () {
                  final v = int.tryParse(_refresh.text.trim());
                  if (v != null) state.setRefreshSeconds(v);
                  _toast(state);
                },
                child: Text(L.t(lang, 'save')),
              ),
            ],
          ),
        ),
        SectionCard(
          title: L.t(lang, 'quickAccess'),
          child: Column(
            children: [
              _LinkRow(
                icon: Icons.notifications_active_outlined,
                label: L.t(lang, 'alerts'),
                onTap: () => _push(const AlertSettingsScreen()),
              ),
              _LinkRow(
                icon: Icons.currency_bitcoin,
                label: L.t(lang, 'exchanges'),
                onTap: () => _push(const ExchangeSettingsScreen()),
              ),
              _LinkRow(
                icon: Icons.history,
                label: L.t(lang, 'history'),
                onTap: () => _push(const HistoryScreen()),
              ),
              _LinkRow(
                icon: Icons.insights,
                label: L.t(lang, 'performance'),
                onTap: () => _push(const PerformanceScreen()),
              ),
              _LinkRow(
                icon: Icons.shield_outlined,
                label: L.t(lang, 'risk'),
                onTap: () => _push(const RiskManagementScreen()),
              ),
              _LinkRow(
                icon: Icons.science_outlined,
                label: lang == 'ar' ? 'تداول BingX التجريبي (VST)' : 'BingX VST demo trading',
                onTap: () => _push(const VstDemoScreen()),
              ),
            ],
          ),
        ),
        SectionCard(
          title: L.t(lang, 'about'),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              KvRow('Version', AppConfig.appVersion),
              KvRow('Repository', 'github.com/${AppConfig.githubOwner}/${AppConfig.githubRepo}'),
              const SizedBox(height: 6),
              Text(L.t(lang, 'disclaimer'),
                  style: const TextStyle(fontSize: 11.5, color: AppColors.muted)),
              const SizedBox(height: 6),
              Text(L.t(lang, 'rescanHint'),
                  style: const TextStyle(fontSize: 11, color: AppColors.muted)),
              const SizedBox(height: 3),
              Text(L.t(lang, 'manualScanHint'),
                  style: const TextStyle(fontSize: 11, color: AppColors.muted)),
            ],
          ),
        ),
      ],
    );
  }

  void _push(Widget page) {
    Navigator.push(context, MaterialPageRoute(builder: (_) => page));
  }
}

class _RadioRow extends StatelessWidget {
  final String label;
  final String? subtitle;
  final bool selected;
  final VoidCallback onTap;

  const _RadioRow({
    required this.label,
    this.subtitle,
    required this.selected,
    required this.onTap,
  });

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
      subtitle: subtitle == null
          ? null
          : Text(subtitle!, style: const TextStyle(fontSize: 10.5, color: AppColors.muted)),
      onTap: onTap,
    );
  }
}

class _LinkRow extends StatelessWidget {
  final IconData icon;
  final String label;
  final VoidCallback onTap;

  const _LinkRow({required this.icon, required this.label, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(icon, color: AppColors.accent),
      title: Text(label),
      trailing: const Icon(Icons.chevron_right, color: AppColors.muted),
      onTap: onTap,
    );
  }
}
