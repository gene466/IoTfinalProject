import 'package:flutter/material.dart';
import 'demo.dart';
import 'live.dart';

const ink = Color(0xff103c39),
    green = Color(0xff007967),
    mint = Color(0xffbdf4d6),
    orange = Color(0xffb74715);
void main() => runApp(const WasteApp());

class WasteApp extends StatelessWidget {
  const WasteApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    title: '智慧清運',
    theme: ThemeData(
      colorScheme: ColorScheme.fromSeed(
        seedColor: green,
      ).copyWith(primary: green, onSurface: ink),
      scaffoldBackgroundColor: const Color(0xfff3f6f4),
    ),
    home: const String.fromEnvironment('API_URL').isEmpty
        ? const Dashboard()
        : const LiveBins(),
  );
}

class Dashboard extends StatefulWidget {
  const Dashboard({super.key});
  @override
  State<Dashboard> createState() => _DashboardState();
}

class _DashboardState extends State<Dashboard> {
  final data = Demo();
  int page = 0;
  @override
  void dispose() {
    data.dispose();
    super.dispose();
  }

  Future<void> confirm(Bin bin) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('確認派車？'),
        content: Text('模擬派遣 car01 前往 ${bin.name}（${bin.id}）清運。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('確認派車'),
          ),
        ],
      ),
    );
    if (yes == true && mounted) {
      data.collect(bin);
      setState(() => page = 1);
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: data,
    builder: (context, _) => Scaffold(
      bottomNavigationBar: NavigationBar(
        backgroundColor: Colors.white,
        indicatorColor: mint,
        height: 70,
        selectedIndex: page,
        onDestinationSelected: (value) => setState(() => page = value),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.delete_outline_rounded),
            selectedIcon: Icon(Icons.delete_rounded),
            label: '垃圾桶',
          ),
          NavigationDestination(
            icon: Icon(Icons.local_shipping_outlined),
            selectedIcon: Icon(Icons.local_shipping),
            label: '清運小車',
          ),
        ],
      ),
      body: SafeArea(
        child: ListView(
          key: ValueKey(page),
          padding: const EdgeInsets.fromLTRB(18, 18, 18, 24),
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    page == 0 ? '垃圾桶總覽' : '清運小車',
                    style: const TextStyle(
                      fontSize: 26,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ),
                const Text(
                  '模擬模式',
                  style: TextStyle(color: green, fontWeight: FontWeight.bold),
                ),
                IconButton(
                  tooltip: '更新模擬資料',
                  onPressed: () {
                    data.refresh();
                    ScaffoldMessenger.of(context)
                      ..hideCurrentSnackBar()
                      ..showSnackBar(
                        const SnackBar(
                          content: Text('已更新模擬資料'),
                          duration: Duration(seconds: 1),
                        ),
                      );
                  },
                  icon: const Icon(Icons.refresh_rounded),
                ),
              ],
            ),
            const SizedBox(height: 16),
            if (page == 0) ...[
              InkWell(
                borderRadius: BorderRadius.circular(22),
                onTap: () => setState(() => page = 1),
                child: banner(),
              ),
              heading(
                '垃圾桶  ·  ${data.bins.length}',
                '${data.bins.where((b) => b.full && b.online).length} 桶待清運',
              ),
              for (final bin in data.bins) binCard(bin),
            ] else ...[
              banner(),
              heading('小車資訊', 'car01'),
              panel([
                detail(Icons.battery_5_bar_rounded, '剩餘電量', '76%'),
                detail(Icons.wifi_rounded, '連線狀態', '線上'),
                detail(
                  Icons.place_outlined,
                  '目前位置',
                  data.busy && data.step == 2 ? '前往清運點' : '集中站',
                ),
                detail(
                  Icons.flag_outlined,
                  '任務目標',
                  data.busy ? data.target!.name : '無',
                ),
              ]),
              heading(data.busy ? '進行中任務' : '最近任務', data.target?.id ?? ''),
              panel(
                data.target == null
                    ? [
                        const Text('尚無清運任務'),
                        TextButton(
                          onPressed: () => setState(() => page = 0),
                          child: const Text('選擇垃圾桶'),
                        ),
                      ]
                    : [
                        Text(data.target!.name, style: strong),
                        for (int i = 0; i < Demo.stages.length; i++)
                          Padding(
                            padding: const EdgeInsets.only(top: 12),
                            child: Row(
                              children: [
                                Icon(
                                  i <= data.step
                                      ? Icons.check_circle
                                      : Icons.circle_outlined,
                                  color: i <= data.step
                                      ? green
                                      : Colors.blueGrey.shade200,
                                  size: 20,
                                ),
                                const SizedBox(width: 12),
                                Text(
                                  Demo.stages[i],
                                  style: TextStyle(
                                    color: i <= data.step
                                        ? ink
                                        : Colors.blueGrey,
                                  ),
                                ),
                              ],
                            ),
                          ),
                      ],
              ),
            ],
          ],
        ),
      ),
    ),
  );

  static const strong = TextStyle(fontWeight: FontWeight.bold, fontSize: 18);
  Widget heading(String title, String note) => Padding(
    padding: const EdgeInsets.fromLTRB(2, 22, 2, 12),
    child: Row(
      children: [
        Expanded(child: Text(title, style: strong)),
        Text(
          note,
          style: const TextStyle(color: green, fontWeight: FontWeight.w600),
        ),
      ],
    ),
  );
  Widget panel(List<Widget> children) => Container(
    margin: const EdgeInsets.only(bottom: 12),
    padding: const EdgeInsets.all(18),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(22),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: children,
    ),
  );
  Widget detail(IconData icon, String label, String value) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 8),
    child: Row(
      children: [
        Icon(icon, color: green, size: 21),
        const SizedBox(width: 10),
        Expanded(child: Text(label)),
        Flexible(
          child: Text(
            value,
            style: const TextStyle(fontWeight: FontWeight.bold),
          ),
        ),
      ],
    ),
  );
  Widget banner() => Container(
    padding: const EdgeInsets.all(20),
    decoration: BoxDecoration(
      color: ink,
      borderRadius: BorderRadius.circular(22),
    ),
    child: Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                '●  car01   線上',
                style: TextStyle(color: mint, fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 6),
              Text(
                data.status,
                style: const TextStyle(
                  color: Colors.white,
                  fontSize: 26,
                  fontWeight: FontWeight.bold,
                ),
              ),
              Text(
                '${data.busy ? data.target!.name : "集中站"}  ·  電量 76%',
                style: const TextStyle(color: Colors.white),
              ),
            ],
          ),
        ),
        const Icon(Icons.local_shipping_rounded, size: 68, color: mint),
        if (page == 0) const Icon(Icons.chevron_right, color: Colors.white),
      ],
    ),
  );

  Widget binCard(Bin bin) {
    final color = !bin.online
        ? Colors.blueGrey
        : bin.full
        ? orange
        : green;
    final active = data.busy && data.target == bin;
    final time = TimeOfDay.fromDateTime(bin.updated).format(context);
    return panel([
      Row(
        children: [
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: color.withValues(alpha: 0.1),
              borderRadius: BorderRadius.circular(14),
            ),
            child: Icon(Icons.delete_outline_rounded, color: color, size: 28),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(bin.name, style: strong),
                Text('${bin.id}  ·  ${bin.online ? "線上" : "離線"}'),
              ],
            ),
          ),
          Text(
            '${bin.fill}%',
            style: TextStyle(
              color: color,
              fontWeight: FontWeight.w800,
              fontSize: 26,
            ),
          ),
        ],
      ),
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 14),
        child: LinearProgressIndicator(
          value: bin.fill / 100,
          color: color,
          backgroundColor: color.withValues(alpha: 0.12),
          minHeight: 9,
          borderRadius: BorderRadius.circular(10),
        ),
      ),
      Row(
        children: [
          Expanded(
            child: Text(
              active
                  ? data.status
                  : !bin.online
                  ? '資料過期'
                  : bin.full
                  ? '需要清運'
                  : '容量正常',
              style: TextStyle(color: color, fontWeight: FontWeight.bold),
            ),
          ),
          Text(
            '更新於 $time',
            style: const TextStyle(fontSize: 12, color: Colors.blueGrey),
          ),
        ],
      ),
      const SizedBox(height: 12),
      SizedBox(
        width: double.infinity,
        child: FilledButton.icon(
          style: FilledButton.styleFrom(
            minimumSize: const Size(0, 46),
            backgroundColor: bin.full ? green : const Color(0xffe3f5ed),
            foregroundColor: bin.full ? Colors.white : green,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(14),
            ),
          ),
          onPressed: data.busy || !bin.online || bin.fill == 0
              ? null
              : () => confirm(bin),
          icon: const Icon(Icons.local_shipping_outlined, size: 19),
          label: Text(
            data.busy
                ? (active ? '清運任務進行中' : '小車忙碌中')
                : !bin.online
                ? '設備離線'
                : bin.fill == 0
                ? '已清空'
                : '派車清運',
          ),
        ),
      ),
    ]);
  }
}
