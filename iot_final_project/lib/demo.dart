import 'dart:async';
import 'package:flutter/foundation.dart';

class Bin {
  Bin(this.id, this.name, this.fill, {this.online = true});
  final String id, name;
  final bool online;
  int fill;
  DateTime updated = DateTime.now();
  bool get full => fill >= 80;
}

class Demo extends ChangeNotifier {
  final bins = [Bin('bin01', '一樓大廳', 85), Bin('bin02', '二樓走廊', 32)];
  static const stages = ['已受理', '小車已接收', '清運中', '已完成'];
  Bin? target;
  int step = 0;
  Timer? _timer;
  bool get busy => target != null && step < stages.length - 1;
  String get status => busy ? stages[step] : '待命中';

  void collect(Bin bin) {
    if (busy || !bin.online || bin.fill == 0) return;
    target = bin;
    step = 0;
    _timer = Timer.periodic(const Duration(seconds: 3), (timer) {
      step++;
      if (!busy) {
        timer.cancel();
        bin.fill = 0;
        bin.updated = DateTime.now();
      }
      notifyListeners();
    });
    notifyListeners();
  }

  void refresh() {
    for (final bin in bins.where((b) => b.online)) {
      bin.updated = DateTime.now();
    }
    notifyListeners();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }
}
