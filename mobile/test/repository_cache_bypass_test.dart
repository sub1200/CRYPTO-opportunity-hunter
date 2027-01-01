import 'package:flutter_test/flutter_test.dart';
import 'package:crypto_opportunity_hunter/services/repository.dart';

void main() {
  test('adds a cache-busting parameter to artifact URLs', () {
    final uri = Repository.cacheBustedUri(
      'https://raw.githubusercontent.com/SUB1200/crypto-opportunity-hunter/main/docs/data/latest.json',
      nonce: 12345,
    );

    expect(uri.queryParameters['_refresh'], '12345');
    expect(uri.path, '/SUB1200/crypto-opportunity-hunter/main/docs/data/latest.json');
  });

  test('preserves existing query parameters when bypassing cache', () {
    final uri = Repository.cacheBustedUri(
      'https://example.com/data.json?limit=80',
      nonce: 67890,
    );

    expect(uri.queryParameters['limit'], '80');
    expect(uri.queryParameters['_refresh'], '67890');
  });
}
