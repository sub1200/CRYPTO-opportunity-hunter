import 'package:flutter_local_notifications/flutter_local_notifications.dart';

import '../core/format.dart';
import '../models/models.dart';

/// System notifications for new signals. Silently degrades if the platform refuses.
class NotificationService {
  static final FlutterLocalNotificationsPlugin _plugin = FlutterLocalNotificationsPlugin();
  static bool _ready = false;

  static Future<void> init() async {
    try {
      const android = AndroidInitializationSettings('@mipmap/ic_launcher');
      const settings = InitializationSettings(android: android);
      await _plugin.initialize(settings);
      final androidPlugin =
          _plugin.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
      await androidPlugin?.requestNotificationsPermission();
      _ready = true;
    } catch (_) {
      _ready = false;
    }
  }

  static Future<void> showSignal(SignalModel s) async {
    if (!_ready) return;
    try {
      const details = NotificationDetails(
        android: AndroidNotificationDetails(
          'signals',
          'Signal alerts',
          channelDescription: 'New opportunity signals and trade plan updates',
          importance: Importance.high,
          priority: Priority.high,
        ),
      );
      await _plugin.show(
        s.id.hashCode & 0x7fffffff,
        '${s.direction} ${s.symbol} · ${s.score.toStringAsFixed(0)}',
        '${s.exchange} · ${s.state} · entry ${fmtPrice(s.plan.entryLow)}–${fmtPrice(s.plan.entryHigh)} · SL ${fmtPrice(s.plan.stopLoss)}',
        details,
      );
    } catch (_) {
      // Notification failures must never break refreshes.
    }
  }
}
