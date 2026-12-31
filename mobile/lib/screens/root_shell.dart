import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/config.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../state/app_state.dart';
import 'dashboard_screen.dart';
import 'notifications_screen.dart';
import 'opportunities_screen.dart';
import 'scanner_screen.dart';
import 'settings_screen.dart';
import 'watchlist_screen.dart';

class RootShell extends StatefulWidget {
  const RootShell({super.key});

  @override
  State<RootShell> createState() => _RootShellState();
}

class _RootShellState extends State<RootShell> {
  int _index = 0;

  static const List<Widget> _tabs = [
    DashboardScreen(),
    OpportunitiesScreen(),
    ScannerScreen(),
    WatchlistScreen(),
    SettingsScreen(),
  ];

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final notifCount = state.notifications.length;

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('Crypto Opportunity Hunter AI',
                style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800)),
            Text(
              'v${AppConfig.appVersion} · ${L.t(lang, 'tagline')}',
              style: const TextStyle(fontSize: 10.5, color: AppColors.muted),
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: L.t(lang, 'notifications'),
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => const NotificationsScreen()),
            ),
            icon: Stack(
              clipBehavior: Clip.none,
              children: [
                const Icon(Icons.notifications_none),
                if (notifCount > 0)
                  Positioned(
                    right: -4,
                    top: -4,
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 1),
                      decoration: BoxDecoration(
                        color: AppColors.bear,
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Text(
                        notifCount > 9 ? '9+' : '$notifCount',
                        style: const TextStyle(fontSize: 9, color: Colors.white),
                      ),
                    ),
                  ),
              ],
            ),
          ),
          IconButton(
            tooltip: L.t(lang, 'refresh'),
            onPressed: state.loading ? null : () => state.refresh(),
            icon: state.loading
                ? const SizedBox(
                    width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.refresh),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: () => state.refresh(),
        color: AppColors.accent,
        backgroundColor: AppColors.card,
        child: IndexedStack(index: _index, children: _tabs),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        backgroundColor: AppColors.surface,
        indicatorColor: AppColors.accent.withOpacity(0.18),
        height: 64,
        destinations: [
          NavigationDestination(
            icon: const Icon(Icons.dashboard_outlined, color: AppColors.muted),
            selectedIcon: const Icon(Icons.dashboard, color: AppColors.accent),
            label: L.t(lang, 'dashboard'),
          ),
          NavigationDestination(
            icon: const Icon(Icons.bolt_outlined, color: AppColors.muted),
            selectedIcon: const Icon(Icons.bolt, color: AppColors.accent),
            label: L.t(lang, 'opportunities'),
          ),
          NavigationDestination(
            icon: const Icon(Icons.search, color: AppColors.muted),
            selectedIcon: const Icon(Icons.search, color: AppColors.accent),
            label: L.t(lang, 'scanner'),
          ),
          NavigationDestination(
            icon: const Icon(Icons.star_border, color: AppColors.muted),
            selectedIcon: const Icon(Icons.star, color: AppColors.accent),
            label: L.t(lang, 'watchlist'),
          ),
          NavigationDestination(
            icon: const Icon(Icons.settings_outlined, color: AppColors.muted),
            selectedIcon: const Icon(Icons.settings, color: AppColors.accent),
            label: L.t(lang, 'settings'),
          ),
        ],
      ),
    );
  }
}
