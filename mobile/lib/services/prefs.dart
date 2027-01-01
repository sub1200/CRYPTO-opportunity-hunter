import 'package:shared_preferences/shared_preferences.dart';

import '../core/config.dart';

/// Thin wrapper around SharedPreferences with defaults.
class Prefs {
  late SharedPreferences _sp;

  Future<void> init() async {
    _sp = await SharedPreferences.getInstance();
  }

  // ---- language / data source
  String get language => _sp.getString('language') ?? 'en';
  set language(String v) => _sp.setString('language', v);

  String get dataSource => _sp.getString('dataSource') ?? 'github';
  set dataSource(String v) => _sp.setString('dataSource', v);

  String get apiBaseUrl => _sp.getString('apiBaseUrl') ?? AppConfig.defaultApiBase;
  set apiBaseUrl(String v) => _sp.setString('apiBaseUrl', v);

  String get artifactsBaseUrl =>
      _sp.getString('artifactsBaseUrl') ?? AppConfig.defaultArtifactsBase;
  set artifactsBaseUrl(String v) => _sp.setString('artifactsBaseUrl', v);

  bool get liveMarketEnabled => _sp.getBool('liveMarketEnabled') ?? false;
  set liveMarketEnabled(bool v) => _sp.setBool('liveMarketEnabled', v);

  int get refreshSeconds => _sp.getInt('refreshSeconds') ?? AppConfig.defaultRefreshSeconds;
  set refreshSeconds(int v) => _sp.setInt('refreshSeconds', v);

  // ---- alerts
  bool get alertsEnabled => _sp.getBool('alertsEnabled') ?? true;
  set alertsEnabled(bool v) => _sp.setBool('alertsEnabled', v);

  bool get alertOnEvents => _sp.getBool('alertOnEvents') ?? true;
  set alertOnEvents(bool v) => _sp.setBool('alertOnEvents', v);

  double get minAlertScore => _sp.getDouble('minAlertScore') ?? 70.0;
  set minAlertScore(double v) => _sp.setDouble('minAlertScore', v);

  // ---- lists
  List<String> get watchlist => _sp.getStringList('watchlist') ?? <String>[];
  set watchlist(List<String> v) => _sp.setStringList('watchlist', v);

  List<String> get seenSignals => _sp.getStringList('seenSignals') ?? <String>[];
  set seenSignals(List<String> v) => _sp.setStringList('seenSignals', v);

  String? get exchangeFilter => _sp.getString('exchangeFilter');
  set exchangeFilter(String? v) => v == null ? _sp.remove('exchangeFilter') : _sp.setString('exchangeFilter', v);

  // ---- notifications
  String? get notificationsJson => _sp.getString('notifications');
  set notificationsJson(String? v) =>
      v == null ? _sp.remove('notifications') : _sp.setString('notifications', v);

  // ---- risk calculator
  double get accountBalance => _sp.getDouble('accountBalance') ?? 1000.0;
  set accountBalance(double v) => _sp.setDouble('accountBalance', v);

  double get riskPercent => _sp.getDouble('riskPercent') ?? 1.0;
  set riskPercent(double v) => _sp.setDouble('riskPercent', v);
}
