/// Formatting helpers shared by screens.
String fmtPrice(double? v) {
  if (v == null || v.isNaN) return '—';
  final a = v.abs();
  if (a >= 1000) return v.toStringAsFixed(2);
  if (a >= 1) return v.toStringAsFixed(4);
  return v.toStringAsFixed(6);
}

String fmtNum(double? v, {int digits = 1}) {
  if (v == null || v.isNaN) return '—';
  return v.toStringAsFixed(digits);
}

String fmtSignedPct(double? v, {int digits = 2}) {
  if (v == null || v.isNaN) return '—';
  final sign = v > 0 ? '+' : '';
  return '$sign${v.toStringAsFixed(digits)}%';
}

String fmtCompact(double? v) {
  if (v == null || v.isNaN) return '—';
  final a = v.abs();
  if (a >= 1e9) return '${(v / 1e9).toStringAsFixed(2)}B';
  if (a >= 1e6) return '${(v / 1e6).toStringAsFixed(2)}M';
  if (a >= 1e3) return '${(v / 1e3).toStringAsFixed(2)}K';
  return v.toStringAsFixed(2);
}

String fmtTimeAgo(DateTime? t, String lang) {
  if (t == null) return '—';
  final diff = DateTime.now().difference(t);
  if (diff.inSeconds < 60) return lang == 'ar' ? 'قبل ${diff.inSeconds} ث' : '${diff.inSeconds}s ago';
  if (diff.inMinutes < 60) return lang == 'ar' ? 'قبل ${diff.inMinutes} د' : '${diff.inMinutes}m ago';
  if (diff.inHours < 24) return lang == 'ar' ? 'قبل ${diff.inHours} س' : '${diff.inHours}h ago';
  return lang == 'ar' ? 'قبل ${diff.inDays} يوم' : '${diff.inDays}d ago';
}

String fmtDateTime(String? iso) {
  if (iso == null || iso.isEmpty) return '—';
  final dt = DateTime.tryParse(iso)?.toLocal();
  if (dt == null) return iso;
  String two(int n) => n.toString().padLeft(2, '0');
  return '${dt.year}-${two(dt.month)}-${two(dt.day)} ${two(dt.hour)}:${two(dt.minute)}';
}

String compactKeyLabel(String key) {
  switch (key) {
    case 'volume_liquidity':
      return 'volume';
    case 'market_structure':
      return 'marketStructure';
    case 'technicals':
      return 'technicals';
    case 'derivatives':
      return 'derivatives';
    case 'multi_timeframe':
      return 'timeframes';
    case 'market_regime':
      return 'btcCondition';
    case 'data_quality':
      return 'dataStatus';
    default:
      return key;
  }
}

double dbl(dynamic v, [double fallback = 0.0]) {
  if (v is num) return v.toDouble();
  if (v is String) return double.tryParse(v) ?? fallback;
  return fallback;
}

double? dblOrNull(dynamic v) {
  if (v is num) return v.toDouble();
  if (v is String) return double.tryParse(v);
  return null;
}
