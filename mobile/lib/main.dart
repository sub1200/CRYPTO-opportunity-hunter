import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'app.dart';
import 'services/notifier.dart';
import 'services/prefs.dart';
import 'services/repository.dart';
import 'state/app_state.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final prefs = Prefs();
  await prefs.init();
  await NotificationService.init();

  final repo = Repository(prefs);
  final state = AppState(prefs: prefs, repo: repo);

  runApp(
    ChangeNotifierProvider<AppState>.value(
      value: state,
      child: const HunterApp(),
    ),
  );

  // Load data and start the refresh timer after the first frame is scheduled.
  state.init();
}
