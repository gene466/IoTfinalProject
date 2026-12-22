import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:iot_final_project/live.dart';

void main() {
  testWidgets('login, actual distance, offline and expiry', (tester) async {
    int reads = 0;
    final client = MockClient((r) async {
      if (r.method == 'POST') {
        return http.Response(
          '{"AuthenticationResult":{"AccessToken":"test"}}',
          200,
        );
      }
      expect(r.headers['Authorization'], 'Bearer test');
      if (r.url.path == '/vehicle') {
        return http.Response(
          '{"online":true,"status":"idle","battery_level":76.5,"charging":true}',
          200,
        );
      }
      if (r.url.path == '/requests') {
        return http.Response('{"requests":[]}', 200);
      }
      expect(r.url.path, '/bins');
      if (++reads == 3) return http.Response('', 401);
      return http.Response(
        '{"bins":[{"device_id":"bin01","fill_level":80,"distance_cm":11,"online":${reads == 1},"status":"full","updated_at":"2026-12-19T00:00:00Z"},{"device_id":"bin02"}]}',
        200,
      );
    });
    await tester.pumpWidget(
      MaterialApp(
        home: LiveBins(
          client: client,
          api: 'https://example.org',
          clientId: 'test',
        ),
      ),
    );
    await tester.tap(find.text('登入'));
    await tester.pumpAndSettle();
    expect(find.textContaining('76.5% · 充電中'), findsOneWidget);
    expect(find.text('80%'), findsOneWidget);
    expect(find.textContaining('11.0 cm'), findsOneWidget);
    expect(find.text('尚未回報'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.textContaining('離線'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.text('登入'), findsOneWidget);
  });

  testWidgets('選擇跨樓層房間、確認派車並取消待辦', (tester) async {
    bool queued = false;
    final client = MockClient((r) async {
      if (r.url.host.startsWith('cognito')) {
        return http.Response(
          '{"AuthenticationResult":{"AccessToken":"test"}}',
          200,
        );
      }
      expect(r.headers['Authorization'], 'Bearer test');
      switch (r.url.path) {
        case '/vehicle':
          return http.Response(
            '{"online":true,"status":"idle","battery_level":76.5,"charging":true}',
            200,
          );
        case '/bins':
          return http.Response(
            '{"bins":[{"device_id":"bin01","online":true}]}',
            200,
          );
        case '/requests':
          return http.Response(
            queued
                ? '{"requests":[{"bin_id":"bin01","status":"queued","room":"b10"}]}'
                : '{"requests":[]}',
            200,
          );
        case '/collect':
          expect(r.method, 'POST');
          expect(r.body, '{"bin_id":"bin01","room":"b10"}');
          expect(r.headers['Idempotency-Key'], isNotEmpty);
          queued = true;
          return http.Response('{}', 202);
        case '/requests/bin01':
          expect(r.method, 'DELETE');
          queued = false;
          return http.Response('{}', 200);
        default:
          throw StateError(r.url.path);
      }
    });
    await tester.pumpWidget(
      MaterialApp(
        home: LiveBins(
          client: client,
          api: 'https://example.org',
          clientId: 'test',
        ),
      ),
    );
    Future<void> tap(String label) async {
      final item = find.text(label).last;
      await tester.ensureVisible(item);
      await tester.tap(item);
      await tester.pumpAndSettle();
    }

    await tap('登入');
    await tap('選擇房間並派車 · bin01');
    await tap('1F 廚房');
    await tap('3F 客房');
    expect(queued, isFalse);
    await tap('確認派車');
    expect(queued, isTrue);
    await tap('取消 bin01 待辦');
    await tap('確認取消');
    expect(queued, isFalse);
  });
}
