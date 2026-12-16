import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:iot_final_project/main.dart';

void main() {
  testWidgets('手機上取消、派車、鎖定與完成', (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(const WasteApp());
    Future<void> tap(String label) async {
      final button = find.text(label).first;
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
    }

    expect(find.text('85%'), findsOneWidget);
    await tap('派車清運');
    await tap('取消');
    await tap('派車清運');
    await tap('確認派車');
    expect(find.text('已受理'), findsWidgets);
    await tap('垃圾桶');
    expect(find.text('派車清運'), findsNothing);
    await tap('清運小車');
    await tester.pump(const Duration(seconds: 3));
    expect(find.text('小車已接收'), findsNWidgets(2));
    await tester.pump(const Duration(seconds: 6));
    expect(find.text('待命中'), findsOneWidget);
    await tap('垃圾桶');
    expect(find.text('0%'), findsOneWidget);
    expect(find.text('派車清運'), findsOneWidget);
  });
}
