import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:crypto_opportunity_hunter/core/format.dart';
import 'package:crypto_opportunity_hunter/widgets/common.dart';

void main() {
  test('formatting helpers handle values and nulls honestly', () {
    expect(fmtPrice(51007.55), '51007.55');
    expect(fmtPrice(62.5), '62.5000');
    expect(fmtPrice(null), '—');
    expect(fmtNum(double.nan), '—');
    expect(fmtSignedPct(1.234), '+1.23%');
    expect(fmtSignedPct(-2.5), '-2.50%');
    expect(fmtCompact(1500000), '1.50M');
    expect(fmtDateTime('not-a-date'), 'not-a-date');
    expect(fmtDateTime(null), '—');
  });

  testWidgets('ScoreBadge renders the score', (WidgetTester tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: Scaffold(body: Center(child: ScoreBadge(score: 82.4)))),
    );
    expect(find.text('82'), findsOneWidget);
  });
}
