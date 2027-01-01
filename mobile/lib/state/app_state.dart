import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../models/models.dart';
import '../services/bingx_live_client.dart';
import '../services/notifier.dart';
import '../services/prefs.dart';
import '../services/repository.dart';

class AppState extends ChangeNotifier {
  final Prefs prefs;
  final Repository repo;
  AppState({required this.prefs, required this.repo});

  DataBundle? bundle;
  bool loading = false;
  String? error;
  DateTime? lastUpdated;
  List<AppNotification> notifications = [];

  Map<String, dynamic>? _chartsCache;
  Map<String, String> _lastStatuses = {};
  Timer? _timer;
  bool _seeded = false;
  bool _manualRefreshQueued = false;

  final Map<String, BingXLiveClient> _liveClients = {};
  final Map<String, StreamSubscription<Map<String, dynamic>>> _liveSubscriptions = {};
  final Map<String, String> _liveChannelSignatures = {};
  final Map<String, Map<String, dynamic>> liveLatestEvents = {};
  bool liveConnected = false;
  String? liveError;
  int liveUpdateCount = 0;
  DateTime? lastLiveUpdateAt;

  Future<void> init() async {
    _loadNotifications();
    await refresh();
    _startTimer();
  }

  void _startTimer() {
    _timer?.cancel();
    _timer = Timer.periodic(Duration(seconds: prefs.refreshSeconds), (_) {
      refresh(silent: true);
    });
  }

  void restartTimer() => _startTimer();

  Future<void> refresh({bool silent = false}) async {
    if (loading) {
      // Do not silently drop a user-requested refresh if an automatic refresh
      // is already running. Queue one follow-up fetch instead.
      if (!silent) _manualRefreshQueued = true;
      return;
    }
    loading = true;
    if (!silent) error = null;
    notifyListeners();
    try {
      final data = await repo.fetchLatest();
      _detectSignalChanges(data);
      bundle = data;
      if (prefs.liveMarketEnabled) unawaited(_syncLiveStreams());
      // This is the data generation/scan time, not the time the phone fetched it.
      lastUpdated = data.generatedAt;
      error = null;
    } catch (e) {
      if (bundle == null) error = e.toString();
    } finally {
      loading = false;
      notifyListeners();
      if (_manualRefreshQueued) {
        _manualRefreshQueued = false;
        scheduleMicrotask(() => refresh());
      }
    }
  }

  // ------------------------------------------------------------ notifications
  void _loadNotifications() {
    try {
      final raw = prefs.notificationsJson;
      if (raw == null || raw.isEmpty) return;
      final list = jsonDecode(raw) as List;
      notifications = list
          .map((e) => AppNotification.fromJson(Map<String, dynamic>.from(e as Map)))
          .toList();
    } catch (_) {
      notifications = [];
    }
  }

  void _saveNotifications() {
    prefs.notificationsJson = jsonEncode(notifications.map((e) => e.toJson()).toList());
  }

  void clearNotifications() {
    notifications = [];
    _saveNotifications();
    notifyListeners();
  }

  void _addNotification(AppNotification n) {
    if (notifications.any((e) => e.id == n.id)) return;
    notifications.insert(0, n);
    if (notifications.length > 60) notifications = notifications.sublist(0, 60);
    _saveNotifications();
  }

  void _detectSignalChanges(DataBundle data) {
    final seen = prefs.seenSignals.toSet();
    final ids = data.signals.map((s) => s.id).toList();

    if (!_seeded && seen.isEmpty) {
      // First launch: remember existing signals without firing a burst of alerts.
      prefs.seenSignals = ids;
      _seeded = true;
      _lastStatuses = {for (final s in data.signals) s.id: s.status};
      return;
    }
    _seeded = true;

    for (final s in data.signals) {
      if (!seen.contains(s.id) && s.score >= prefs.minAlertScore) {
        _addNotification(AppNotification(
          id: '${s.id}:new',
          title: '${s.direction} ${s.symbol} · ${s.score.toStringAsFixed(0)}',
          body: '${s.exchange} · ${s.state} · ${s.category}',
          time: DateTime.now(),
          signalId: s.id,
        ));
        if (prefs.alertsEnabled) {
          NotificationService.showSignal(s);
        }
        seen.add(s.id);
      }
    }
    prefs.seenSignals = seen.toList();

    if (prefs.alertsEnabled && prefs.alertOnEvents) {
      for (final s in data.signals) {
        final prev = _lastStatuses[s.id];
        if (prev != null && prev != s.status) {
          _addNotification(AppNotification(
            id: '${s.id}:${s.status}',
            title: '${s.symbol} → ${s.status}',
            body: '${s.direction} · ${s.exchange} · score ${s.score.toStringAsFixed(0)}',
            time: DateTime.now(),
            signalId: s.id,
          ));
        }
        _lastStatuses[s.id] = s.status;
      }
    } else {
      _lastStatuses = {for (final s in data.signals) s.id: s.status};
    }
  }

  // ------------------------------------------------------------ data helpers
  List<Opportunity> get filteredOpportunities {
    final items = bundle?.opportunities ?? const <Opportunity>[];
    final filter = prefs.exchangeFilter;
    if (filter == null || filter.isEmpty) return items;
    return items.where((o) => o.exchange == filter).toList();
  }

  List<SignalModel> get filteredSignals {
    final items = bundle?.signals ?? const <SignalModel>[];
    final filter = prefs.exchangeFilter;
    if (filter == null || filter.isEmpty) return items;
    return items.where((s) => s.exchange == filter).toList();
  }

  List<String> get availableExchanges {
    final set = <String>{};
    for (final m in bundle?.markets ?? const <MarketRow>[]) {
      set.add(m.exchange);
    }
    for (final s in bundle?.signals ?? const <SignalModel>[]) {
      set.add(s.exchange);
    }
    final list = set.toList()..sort();
    return list;
  }

  Future<Map<String, dynamic>?> analysisFor(
      String symbol, String exchange, String marketType) async {
    final key = '$exchange:$marketType:$symbol';
    final local = bundle?.analyses[key];
    if (local is Map) return Map<String, dynamic>.from(local);
    if (prefs.dataSource == 'api') {
      final remote = await repo.fetchAnalysis(symbol, exchange, marketType);
      if (remote != null) return remote;
    }
    return null;
  }

  Future<SignalModel> fullSignal(SignalModel s) async {
    if (s.reasonsForSignal.isNotEmpty || prefs.dataSource != 'api') return s;
    final doc = await repo.fetchSignal(s.id);
    if (doc == null) return s;
    return SignalModel.fromJson(Map<String, dynamic>.from(doc));
  }

  Future<List<List<double>>> candlesFor(
      String symbol, String exchange, String marketType, String timeframe) async {
    if (prefs.dataSource == 'api') {
      try {
        return await repo.fetchCandles(symbol, exchange, marketType, timeframe);
      } catch (_) {
        return [];
      }
    }
    try {
      _chartsCache ??= await repo.fetchCharts();
    } catch (_) {
      _chartsCache = {};
    }
    final entry = _chartsCache?['$exchange:$marketType:$symbol'];
    if (entry is! Map) return [];
    if (entry['timeframe'] != timeframe) return [];
    return Repository.parseCandles(entry['candles']);
  }

  // ------------------------------------------------------------ mutations
  void setLanguage(String lang) {
    prefs.language = lang;
    notifyListeners();
  }

  Future<void> setDataSource(String source) async {
    prefs.dataSource = source;
    _chartsCache = null;
    notifyListeners();
    await refresh();
  }

  void setApiBaseUrl(String url) {
    prefs.apiBaseUrl = url;
    if (prefs.liveMarketEnabled) unawaited(_syncLiveStreams(force: true));
    notifyListeners();
  }

  Future<void> setLiveMarketEnabled(bool enabled) async {
    prefs.liveMarketEnabled = enabled;
    if (enabled) {
      await _syncLiveStreams(force: true);
    } else {
      await _stopLiveStreams();
    }
    notifyListeners();
  }

  Future<void> _syncLiveStreams({bool force = false}) async {
    final markets = bundle?.markets ?? const <MarketRow>[];
    final channelsByType = <String, List<String>>{'spot': [], 'swap': []};
    for (final market in markets.where((m) => m.exchange.toLowerCase() == 'bingx')) {
      if (!channelsByType.containsKey(market.marketType)) continue;
      final symbol = market.symbol.split(':').first.replaceAll('/', '-').toUpperCase();
      if (!symbol.endsWith('-USDT') || !RegExp(r'^[A-Z0-9]{2,20}-USDT').hasMatch(symbol)) continue;
      final channel = symbol + '@ticker';
      if (!channelsByType[market.marketType]!.contains(channel)) {
        channelsByType[market.marketType]!.add(channel);
      }
    }

    for (final type in ['spot', 'swap']) {
      final channels = channelsByType[type]!.take(200).toList();
      final signature = channels.join(',');
      if (channels.isEmpty) {
        await _stopLiveType(type);
        continue;
      }
      if (!force && _liveChannelSignatures[type] == signature) continue;
      await _stopLiveType(type);
      try {
        final client = BingXLiveClient();
        final uri = BingXLiveClient.buildUri(prefs.apiBaseUrl, type, channels);
        _liveClients[type] = client;
        _liveChannelSignatures[type] = signature;
        _liveSubscriptions[type] = client.events.listen(
          (event) {
            if (event['_status'] == 'connected') {
              liveConnected = true;
              liveError = null;
            } else if (event['_status'] == 'reconnecting') {
              liveConnected = false;
            } else {
              final channel = event['dataType']?.toString();
              if (channel != null) liveLatestEvents[type + ':' + channel] = event;
              liveUpdateCount++;
              lastLiveUpdateAt = DateTime.now();
            }
            if (liveUpdateCount % 10 == 0 || event.containsKey('_status')) {
              notifyListeners();
            }
          },
          onError: (Object error) {
            liveConnected = false;
            liveError = error.runtimeType.toString();
            notifyListeners();
          },
        );
        client.connect(uri);
      } catch (e) {
        liveConnected = false;
        liveError = e.toString();
        notifyListeners();
      }
    }
  }

  Future<void> _stopLiveType(String type) async {
    await _liveSubscriptions.remove(type)?.cancel();
    final client = _liveClients.remove(type);
    await client?.dispose();
    _liveChannelSignatures.remove(type);
  }

  Future<void> _stopLiveStreams() async {
    await _stopLiveType('spot');
    await _stopLiveType('swap');
    liveConnected = false;
    liveError = null;
    liveLatestEvents.clear();
  }
  void setArtifactsBaseUrl(String url) {
    prefs.artifactsBaseUrl = url;
    _chartsCache = null;
    notifyListeners();
  }

  void setRefreshSeconds(int seconds) {
    prefs.refreshSeconds = seconds.clamp(15, 3600).toInt();
    restartTimer();
    notifyListeners();
  }

  void setAlertsEnabled(bool v) {
    prefs.alertsEnabled = v;
    notifyListeners();
  }

  void setAlertOnEvents(bool v) {
    prefs.alertOnEvents = v;
    notifyListeners();
  }

  void setMinAlertScore(double v) {
    prefs.minAlertScore = v;
    notifyListeners();
  }

  void setExchangeFilter(String? ex) {
    prefs.exchangeFilter = ex;
    notifyListeners();
  }

  void toggleWatchlist(String key) {
    final list = prefs.watchlist;
    if (list.contains(key)) {
      list.remove(key);
    } else {
      list.add(key);
    }
    prefs.watchlist = list;
    notifyListeners();
  }

  bool isWatched(String key) => prefs.watchlist.contains(key);

  void setAccountBalance(double v) {
    prefs.accountBalance = v;
    notifyListeners();
  }

  void setRiskPercent(double v) {
    prefs.riskPercent = v.clamp(0.1, 10.0).toDouble();
    notifyListeners();
  }

  @override
  void dispose() {
    _timer?.cancel();
    for (final sub in _liveSubscriptions.values) {
      sub.cancel();
    }
    for (final client in _liveClients.values) {
      client.dispose();
    }
    super.dispose();
  }
}
).hasMatch(symbol)) continue;
      final channel = '${symbol}@ticker';
      if (!channelsByType[market.marketType]!.contains(channel)) {
        channelsByType[market.marketType]!.add(channel);
      }
    }

    for (final type in ['spot', 'swap']) {
      final channels = channelsByType[type]!.take(200).toList();
      final signature = channels.join(',');
      if (channels.isEmpty) {
        await _stopLiveType(type);
        continue;
      }
      if (!force && _liveChannelSignatures[type] == signature) continue;
      await _stopLiveType(type);
      try {
        final client = BingXLiveClient();
        final uri = BingXLiveClient.buildUri(prefs.apiBaseUrl, type, channels);
        _liveClients[type] = client;
        _liveChannelSignatures[type] = signature;
        _liveSubscriptions[type] = client.events.listen(
          (event) {
            if (event['_status'] == 'connected') {
              liveConnected = true;
              liveError = null;
            } else if (event['_status'] == 'reconnecting') {
              liveConnected = false;
            } else {
              final channel = event['dataType']?.toString();
              if (channel != null) liveLatestEvents['$type:$channel'] = event;
              liveUpdateCount++;
              lastLiveUpdateAt = DateTime.now();
            }
            if (liveUpdateCount % 10 == 0 || event.containsKey('_status')) {
              notifyListeners();
            }
          },
          onError: (Object error) {
            liveConnected = false;
            liveError = error.runtimeType.toString();
            notifyListeners();
          },
        );
        client.connect(uri);
      } catch (e) {
        liveConnected = false;
        liveError = e.toString();
        notifyListeners();
      }
    }
  }

  Future<void> _stopLiveType(String type) async {
    await _liveSubscriptions.remove(type)?.cancel();
    final client = _liveClients.remove(type);
    await client?.dispose();
    _liveChannelSignatures.remove(type);
  }

  Future<void> _stopLiveStreams() async {
    await _stopLiveType('spot');
    await _stopLiveType('swap');
    liveConnected = false;
    liveError = null;
    liveLatestEvents.clear();
  }

  void setArtifactsBaseUrl(String url) {
    prefs.artifactsBaseUrl = url;
    _chartsCache = null;
    notifyListeners();
  }

  void setRefreshSeconds(int seconds) {
    prefs.refreshSeconds = seconds.clamp(15, 3600).toInt();
    restartTimer();
    notifyListeners();
  }

  void setAlertsEnabled(bool v) {
    prefs.alertsEnabled = v;
    notifyListeners();
  }

  void setAlertOnEvents(bool v) {
    prefs.alertOnEvents = v;
    notifyListeners();
  }

  void setMinAlertScore(double v) {
    prefs.minAlertScore = v;
    notifyListeners();
  }

  void setExchangeFilter(String? ex) {
    prefs.exchangeFilter = ex;
    notifyListeners();
  }

  void toggleWatchlist(String key) {
    final list = prefs.watchlist;
    if (list.contains(key)) {
      list.remove(key);
    } else {
      list.add(key);
    }
    prefs.watchlist = list;
    notifyListeners();
  }

  bool isWatched(String key) => prefs.watchlist.contains(key);

  void setAccountBalance(double v) {
    prefs.accountBalance = v;
    notifyListeners();
  }

  void setRiskPercent(double v) {
    prefs.riskPercent = v.clamp(0.1, 10.0).toDouble();
    notifyListeners();
  }

  @override
  void dispose() {
    _timer?.cancel();
    for (final subscription in _liveSubscriptions.values) {
      unawaited(subscription.cancel());
    }
    for (final client in _liveClients.values) {
      unawaited(client.dispose());
    }
    super.dispose();
  }
}
