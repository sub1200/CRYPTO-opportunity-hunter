import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:http/http.dart' as http;

import '../lib/services/vst_demo_api.dart';

void main() {
  group('VstDemoApi', () {
    test('status uses the public VST status endpoint', () async {
      final client = MockClient((request) async {
        expect(request.url.path, '/api/v1/vst/status');
        expect(request.headers.containsKey('X-Hunter-VST-Token'), isFalse);
        return http.Response(jsonEncode({'enabled': true, 'live_trading': false}), 200);
      });
      final api = VstDemoApi(client: client);
      expect((await api.status('http://localhost:8000'))['enabled'], isTrue);
      api.close();
    });

    test('private balance sends the backend access token', () async {
      final client = MockClient((request) async {
        expect(request.headers['X-Hunter-VST-Token'], 'test-token');
        expect(request.url.path, '/api/v1/vst/balance');
        return http.Response(jsonEncode({'environment': 'VST_DEMO'}), 200);
      });
      final api = VstDemoApi(client: client);
      expect((await api.balance('http://localhost:8000', 'test-token'))['environment'], 'VST_DEMO');
      api.close();
    });

    test('order request includes exact demo confirmation and payload', () async {
      final client = MockClient((request) async {
        expect(request.method, 'POST');
        expect(request.url.path, '/api/v1/vst/orders');
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        expect(body['confirmation'], 'PLACE VST DEMO ORDER');
        expect(body['symbol'], 'BTC-USDT');
        expect(body['side'], 'BUY');
        expect(body['quantity'], 0.001);
        return http.Response(jsonEncode({'accepted': true}), 200);
      });
      final api = VstDemoApi(client: client);
      expect((await api.placeOrder('http://localhost:8000', 't', symbol: 'BTC-USDT', side: 'BUY', quantity: 0.001))['accepted'], isTrue);
      api.close();
    });

    test('rejects invalid URL before making a request', () async {
      final api = VstDemoApi(client: MockClient((_) async => http.Response('{}', 200)));
      await expectLater(api.status('file:///tmp'), throwsA(isA<FormatException>()));
      api.close();
    });

    test('surfaces backend authorization errors', () async {
      final api = VstDemoApi(client: MockClient((_) async =>
          http.Response(jsonEncode({'detail': {'error': 'vst_unauthorized'}}), 401)));
      await expectLater(api.balance('http://localhost:8000', 'wrong'),
          throwsA(isA<VstApiException>().having((e) => e.statusCode, 'statusCode', 401)));
      api.close();
    });
  });
test('order history is scoped to the requested symbol', () async {
    final api = VstDemoApi(client: MockClient((request) async {
      expect(request.url.path, '/api/v1/vst/orders');
      expect(request.url.queryParameters['symbol'], 'BTC-USDT');
      expect(request.url.queryParameters['limit'], '50');
      expect(request.headers['X-Hunter-VST-Token'], 't');
      return http.Response(jsonEncode({'orders': []}), 200);
    }));
    expect((await api.orderHistory('http://localhost:8000', 't', symbol: 'BTC-USDT'))['orders'], isEmpty);
    api.close();
  });

  test('close position sends one exact position ID and confirmation', () async {
    final api = VstDemoApi(client: MockClient((request) async {
      expect(request.method, 'POST');
      expect(request.url.path, '/api/v1/vst/positions/close');
      final body = jsonDecode(request.body) as Map<String, dynamic>;
      expect(body['position_id'], '123456');
      expect(body['confirmation'], 'CLOSE VST DEMO POSITION');
      return http.Response(jsonEncode({'accepted': true}), 200);
    }));
    expect((await api.closePosition('http://localhost:8000', 't', positionId: '123456'))['accepted'], isTrue);
    api.close();
  });
  });
}
