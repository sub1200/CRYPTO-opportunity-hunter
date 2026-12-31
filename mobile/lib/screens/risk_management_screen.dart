import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../core/format.dart';
import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../state/app_state.dart';
import '../widgets/common.dart';

class RiskManagementScreen extends StatefulWidget {
  const RiskManagementScreen({super.key});

  @override
  State<RiskManagementScreen> createState() => _RiskManagementScreenState();
}

class _RiskManagementScreenState extends State<RiskManagementScreen> {
  late TextEditingController _balance;
  late TextEditingController _risk;
  String? _signalId;

  @override
  void initState() {
    super.initState();
    final prefs = context.read<AppState>().prefs;
    _balance = TextEditingController(text: prefs.accountBalance.toStringAsFixed(0));
    _risk = TextEditingController(text: prefs.riskPercent.toString());
  }

  @override
  void dispose() {
    _balance.dispose();
    _risk.dispose();
    super.dispose();
  }

  void _save(AppState state) {
    final b = double.tryParse(_balance.text.replaceAll(',', '.'));
    final r = double.tryParse(_risk.text.replaceAll(',', '.'));
    if (b != null && b > 0) state.setAccountBalance(b);
    if (r != null && r > 0) state.setRiskPercent(r);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(L.t(state.prefs.language, 'saved'))),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final lang = state.prefs.language;
    final signals = state.filteredSignals;
    SignalModel? selected;
    for (final s in signals) {
      if (s.id == _signalId) {
        selected = s;
        break;
      }
    }
    if (selected == null && signals.isNotEmpty) selected = signals.first;
    final current = selected;

    final balance = double.tryParse(_balance.text.replaceAll(',', '.')) ?? 0;
    final riskPct = double.tryParse(_risk.text.replaceAll(',', '.')) ?? 0;
    final riskAmount = balance * riskPct / 100;

    double notional = 0;
    double qty = 0;
    if (selected != null) {
      final entry = selected.plan.entryMid;
      final stopDist = (entry - selected.plan.stopLoss).abs();
      final riskFrac = entry > 0 ? stopDist / entry : 0;
      if (riskFrac > 0) {
        notional = riskAmount / riskFrac;
        qty = entry > 0 ? notional / entry : 0;
      }
    }

    return Scaffold(
      appBar: AppBar(title: Text(L.t(lang, 'risk'))),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
        children: [
          SectionCard(
            title: L.t(lang, 'accountBalance'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                TextField(
                  controller: _balance,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(labelText: L.t(lang, 'accountBalance')),
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _risk,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(labelText: L.t(lang, 'riskPerTrade')),
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: 10),
                Align(
                  alignment: Alignment.centerRight,
                  child: FilledButton(
                    onPressed: () => _save(state),
                    child: Text(L.t(lang, 'save')),
                  ),
                ),
              ],
            ),
          ),
          SectionCard(
            title: L.t(lang, 'positionSize'),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (current == null)
                  Text(L.t(lang, 'noSignals'),
                      style: const TextStyle(fontSize: 12, color: AppColors.muted))
                else ...[
                  DropdownButtonFormField<String>(
                    value: current.id,
                    isExpanded: true,
                    items: signals
                        .map(
                          (s) => DropdownMenuItem<String>(
                            value: s.id,
                            child: Text(
                              '${s.symbol} · ${s.direction} · ${s.score.toStringAsFixed(0)}',
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        )
                        .toList(),
                    onChanged: (v) => setState(() => _signalId = v),
                    decoration: InputDecoration(labelText: L.t(lang, 'activeSignals')),
                  ),
                  const SizedBox(height: 12),
                  KvRow(L.t(lang, 'entryZone'),
                      '${fmtPrice(current.plan.entryLow)} – ${fmtPrice(current.plan.entryHigh)}'),
                  KvRow(L.t(lang, 'stopLoss'), fmtPrice(current.plan.stopLoss),
                      valueColor: AppColors.bear),
                  KvRow(L.t(lang, 'rr'), fmtNum(current.plan.riskReward, digits: 2)),
                  const Divider(height: 24),
                  KvRow('Risk amount', '${riskAmount.toStringAsFixed(2)} USDT',
                      valueColor: AppColors.warn),
                  KvRow(L.t(lang, 'positionSize'), '${notional.toStringAsFixed(2)} USDT',
                      valueColor: AppColors.accent),
                  KvRow('Quantity', qty.toStringAsFixed(6)),
                  KvRow(
                    'Stop distance',
                    current.plan.entryMid > 0
                        ? '${((current.plan.entryMid - current.plan.stopLoss).abs() / current.plan.entryMid * 100).toStringAsFixed(2)}%'
                        : '—',
                  ),
                ],
              ],
            ),
          ),
          SectionCard(
            child: Text(L.t(lang, 'riskNote'),
                style: const TextStyle(fontSize: 12, color: AppColors.muted, height: 1.4)),
          ),
          SectionCard(
            child: Text(L.t(lang, 'disclaimer'),
                style: const TextStyle(fontSize: 11, color: AppColors.muted)),
          ),
        ],
      ),
    );
  }
}
