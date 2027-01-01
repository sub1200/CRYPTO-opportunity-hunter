import 'package:flutter_test/flutter_test.dart';
import 'package:crypto_opportunity_hunter/services/repository.dart';

void main() {
  test('uses the last completed scan time, not the current refresh time', () {
    final timestamp = Repository.apiDataTimestamp({
      'time': '2027-01-01T10:05:00Z',
      'last_scan': {'finished_at': '2027-01-01T09:50:00Z'},
    });

    expect(timestamp, DateTime.parse('2027-01-01T09:50:00Z'));
  });

  test('returns null when the API has no completed scan timestamp', () {
    expect(Repository.apiDataTimestamp({'time': '2027-01-01T10:05:00Z'}), isNull);
    expect(Repository.apiDataTimestamp({'last_scan': null}), isNull);
  });
}
