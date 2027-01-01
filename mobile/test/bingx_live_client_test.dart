import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:crypto_opportunity_hunter/services/bingx_live_client.dart';

void main() {
  group('BingXLiveClient', () {
    test('buildUri maps HTTPS API URL to secure websocket endpoint', () {
      final uri = BingXLiveClient.buildUri(
        'https://api.example.com/',
        'spot',
        ['BTC-USDT@ticker', 'ETH-USDT@ticker'],
      );

      expect(uri.scheme, 'wss');
      expect(uri.host, 'api.example.com');
      expect(uri.path, '/ws/v1/market');
      expect(uri.queryParameters['market_type'], 'spot');
      expect(uri.queryParameters['channels'], 'BTC-USDT@ticker,ETH-USDT@ticker');
    });

    test('buildUri maps local HTTP API URL to websocket endpoint', () {
      final uri = BingXLiveClient.buildUri(
        'http://10.0.2.2:8000',
        'swap',
        ['BTC-USDT@ticker'],
      );
      expect(uri.scheme, 'ws');
      expect(uri.port, 8000);
      expect(uri.queryParameters['market_type'], 'swap');
    });

    test('rejects invalid market type and oversized channel lists', () {
      expect(
        () => BingXLiveClient.buildUri('https://api.example.com', 'margin', ['BTC-USDT@ticker']),
        throwsArgumentError,
      );
      expect(
        () => BingXLiveClient.buildUri(
          'https://api.example.com',
          'spot',
          List<String>.generate(201, (i) => 'COIN$i-USDT@ticker'),
        ),
        throwsArgumentError,
      );
    });

    test('extracts valid prices from object and list ticker payloads', () {
      expect(
        BingXLiveClient.tickerPrice({
          'data': {'lastPrice': '123.45'}
        }),
        123.45,
      );
      expect(
        BingXLiveClient.tickerPrice({
          'data': [
            {'last': 456.7}
          ]
        }),
        456.7,
      );
      expect(BingXLiveClient.tickerPrice({'data': {'lastPrice': 'NaN'}}), isNull);
      expect(BingXLiveClient.tickerPrice({'data': {'lastPrice': '-1'}}), isNull);
      expect(BingXLiveClient.tickerPrice({'data': {}}), isNull);
    });

    test('parses JSON text and binary websocket frames', () {
      const payload = '{"dataType":"BTC-USDT@ticker","data":{"lastPrice":"123"}}';
      expect(BingXLiveClient.parseFrame(payload)?['dataType'], 'BTC-USDT@ticker');
      expect(
        BingXLiveClient.parseFrame(utf8.encode(payload))?['dataType'],
        'BTC-USDT@ticker',
      );
      expect(BingXLiveClient.parseFrame('not-json'), isNull);
    });
  });
}
