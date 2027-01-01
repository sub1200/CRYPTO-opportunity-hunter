import 'package:flutter_test/flutter_test.dart';
import 'package:crypto_opportunity_hunter/services/repository.dart';

void main() {
  test('uses the completed scan timestamp for published artifacts', () {
    final bundle = Repository.fromLatestJson({
      'generated_at': '2027-01-01T10:05:00Z',
      'scan': {'finished_at': '2027-01-01T09:50:00Z'},
    });

    expect(bundle.generatedAt, DateTime.parse('2027-01-01T09:50:00Z'));
  });

  test('falls back to artifact generation time when scan time is absent', () {
    final bundle = Repository.fromLatestJson({
      'generated_at': '2027-01-01T10:05:00Z',
      'scan': {},
    });

    expect(bundle.generatedAt, DateTime.parse('2027-01-01T10:05:00Z'));
  });

  test('rejects malformed, non-finite and impossible OHLCV candles', () {
    final candles = Repository.parseCandles([
      [1735722000000, 100, 110, 95, 105, 20],
      [1735722060000, 100, 90, 95, 105, 20],
      [1735722120000, 100, double.nan, 95, 105, 20],
      [1735722180000, 100, 110, 95, 105, -1],
      [1735722240000, 0, 110, 95, 105, 20],
      [1735722300000, 100, 110, 95, 105],
      ['bad', 100, 110, 95, 105, 20],
    ]);

    expect(candles, hasLength(1));
    expect(candles.single, [1735722000000, 100, 110, 95, 105, 20]);
  });
}
