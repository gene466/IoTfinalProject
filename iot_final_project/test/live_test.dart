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
}
