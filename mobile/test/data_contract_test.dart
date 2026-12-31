import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:crypto_opportunity_hunter/services/repository.dart';

/// Contract test: the Flutter app must be able to consume the exact JSON
/// artifacts published by the Python engine (docs/data/latest.json).
void main() {
  test('parses the real latest.json artifact produced by the engine', () {
    final f = File('../docs/data/latest.json');
    expect(f.existsSync(), isTrue, reason: 'run the scanner first to publish docs/data/latest.json');

    final j = jsonDecode(f.readAsStringSync()) as Map<String, dynamic>;
    final b = Repository.fromLatestJson(j);

    expect(b.generatedAt, isNotNull);
    expect(b.opportunities, isNotEmpty);
    expect(b.signals, isNotEmpty);
    expect(b.markets, isNotEmpty);

    final s = b.signals.first;
    expect(s.id, isNotEmpty);
    expect(s.symbol, contains('/'));
    expect(s.direction, anyOf('LONG', 'SHORT'));
    expect(s.score, inInclusiveRange(0, 100));
    expect(s.plan.stopLoss, isNot(0));
    expect(s.plan.tp1, isNot(0));
    expect(s.plan.entryHigh, greaterThanOrEqualTo(s.plan.entryLow));
    expect(s.reasonsForSignal, isNotNull);
    expect(s.invalidationConditions, isNotNull);

    final o = b.opportunities.first;
    expect(o.symbol, isNotEmpty);
    expect(o.score, inInclusiveRange(0, 100));
  });

  test('parses the signals.json and performance.json artifacts', () {
    final s = jsonDecode(File('../docs/data/signals.json').readAsStringSync()) as Map<String, dynamic>;
    final items = (s['items'] as List).cast<Map<String, dynamic>>();
    expect(items, isNotEmpty);
    expect(items.first['id'], isNotEmpty);

    final p = jsonDecode(File('../docs/data/performance.json').readAsStringSync()) as Map<String, dynamic>;
    expect(p.containsKey('paper'), isTrue);
    expect(p.containsKey('backtest'), isTrue);
  });
}
