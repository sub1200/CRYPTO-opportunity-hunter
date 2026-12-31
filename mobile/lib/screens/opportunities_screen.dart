import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/i18n.dart';
import '../core/theme.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';
import '../widgets/opportunity_tile.dart';

class OpportunitiesScreen extends StatelessWidget {
  const OpportunitiesScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final lang = context.select<AppState, String>((s) => s.prefs.language);
    return DefaultTabController(
      length: 3,
      child: Column(
        children: [
          Container(
            color: AppColors.bg,
            child: TabBar(
              labelColor: AppColors.accent,
              unselectedLabelColor: AppColors.muted,
              indicatorColor: AppColors.accent,
              dividerColor: Colors.transparent,
              tabs: [
                Tab(text: L.t(lang, 'all')),
                Tab(text: L.t(lang, 'long')),
                Tab(text: L.t(lang, 'short')),
              ],
            ),
          ),
          const Expanded(
            child: TabBarView(
              children: [
                _OppList(direction: null),
                _OppList(direction: 'LONG'),
                _OppList(direction: 'SHORT'),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _OppList extends StatelessWidget {
  final String? direction;
  const _OppList({this.direction});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    var items = state.filteredOpportunities;
    if (direction != null) {
      items = items.where((o) => o.direction == direction).toList();
    }
    items = [...items]..sort((a, b) => b.score.compareTo(a.score));

    if (items.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          SizedBox(
            height: 220,
            child: EmptyState(icon: Icons.bolt, title: L.t(lang, 'noOpportunities')),
          ),
        ],
      );
    }
    return ListView.separated(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
      itemCount: items.length + 1,
      separatorBuilder: (_, __) => const Divider(height: 1),
      itemBuilder: (context, i) {
        if (i == 0) {
          return Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Text(
              '${items.length} · ${state.prefs.exchangeFilter ?? L.t(lang, 'allExchanges')}',
              style: const TextStyle(fontSize: 11.5, color: AppColors.muted),
            ),
          );
        }
        return OpportunityTile(opportunity: items[i - 1]);
      },
    );
  }
}
