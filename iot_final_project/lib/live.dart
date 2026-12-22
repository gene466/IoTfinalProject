import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

const _api = String.fromEnvironment('API_URL');
const _clientId = String.fromEnvironment('CLIENT_ID');
const _region = String.fromEnvironment(
  'AWS_REGION',
  defaultValue: 'ap-southeast-2',
);

const rooms = [
  '1F 廚房',
  '1F 餐廳',
  '1F 客廳',
  '1F 書房',
  '2F 主臥室',
  '2F 兒童房',
  '2F 休閒室',
  '2F 浴室',
  '3F 工作室',
  '3F 客房',
  '3F 健身房',
  '3F 閱讀室',
];
const phases = {
  'idle': '待命',
  'drive': '前往垃圾桶',
  'settle': '靠站定位',
  'wait': '等待實體桶倒完',
  'dumped': '倒桶完成',
  'back': '前往戶外',
  'unload': '草坪垃圾桶卸貨',
  'failed': '任務失敗',
  'queued': '排隊中',
  'assigned': '已派車',
  'completed': '清運完成',
  'cancelled': '已取消',
};
typedef RecordMap = Map<String, dynamic>;

class LiveBins extends StatefulWidget {
  const LiveBins({
    super.key,
    this.client,
    this.api = _api,
    this.clientId = _clientId,
  });
  final http.Client? client;
  final String api, clientId;
  @override
  State<LiveBins> createState() => _LiveBinsState();
}

class _LiveBinsState extends State<LiveBins> {
  final user = TextEditingController();
  final password = TextEditingController();
  late final http.Client client = widget.client ?? http.Client();
  Timer? timer;
  String? token, error;
  List<Map<String, dynamic>>? bins;
  bool loading = false;
  int session = 0;
  RecordMap car = {};
  List<RecordMap> requests = [];
  bool sending = false;

  Future<http.Response> call(
    String method,
    String path, [
    RecordMap? body,
  ]) async {
    final req = http.Request(method, Uri.parse('${widget.api}/$path'));
    req.headers['Authorization'] = 'Bearer $token';
    if (body != null) {
      req.headers['Content-Type'] = 'application/json';
      req.headers['Idempotency-Key'] = DateTime.now().microsecondsSinceEpoch
          .toString();
      req.body = jsonEncode(body);
    }
    return http.Response.fromStream(await client.send(req));
  }

  Future<void> schedule(String id, {bool cancel = false}) async {
    final current = session;
    int room = id == 'bin02' ? 1 : 0;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(cancel ? '取消 $id 待辦？' : '派車至 $id'),
        content: cancel
            ? null
            : Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  DropdownButtonFormField<int>(
                    initialValue: room,
                    decoration: const InputDecoration(labelText: '本趟靠站位置'),
                    items: [
                      for (int i = 0; i < rooms.length; i++)
                        DropdownMenuItem(value: i, child: Text(rooms[i])),
                    ],
                    onChanged: (value) => room = value!,
                  ),
                  const SizedBox(height: 16),
                  Text('車輛到站後，實體 $id 會開啟底板。請先放好接料容器並移開雙手。倒完後車輛會前往草坪垃圾桶卸貨。'),
                ],
              ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('返回'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(cancel ? '確認取消' : '確認派車'),
          ),
        ],
      ),
    );
    if (!mounted || current != session || confirmed != true || sending) return;
    setState(() => sending = true);
    String message;
    try {
      final response =
          await (cancel
                  ? call('DELETE', 'requests/$id')
                  : call('POST', 'collect', {
                      'bin_id': id,
                      'room': 'b${room + 1}',
                    }))
              .timeout(const Duration(seconds: 10));
      if (!mounted || current != session) return;
      if (response.statusCode == 401 || response.statusCode == 403) {
        logout('登入已失效，請重新登入');
        return;
      }
      message = switch (response.statusCode) {
        200 || 202 => cancel ? '待辦已取消' : '$id 已受理，請查看排程',
        409 => '排程已變更，請確認最新任務',
        _ => '無法確認結果，請先檢查排程',
      };
    } catch (_) {
      message = '連線中斷，請先檢查排程，避免重複派車';
    }
    if (!mounted || current != session) return;
    setState(() => sending = false);
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
    await refresh();
  }

  Widget controls(String id, bool online) {
    final r = requests.where((item) => item['bin_id'] == id).firstOrNull;
    final status = r?['status'];
    final queued = status == 'queued';
    final busy = queued || status == 'assigned';
    final index =
        (int.tryParse((r?['room'] as String? ?? '').replaceFirst('b', '')) ??
            (id == 'bin02' ? 2 : 1)) -
        1;
    return Padding(
      padding: const EdgeInsets.only(bottom: 20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (r != null && status != 'idle')
            Text('${phases[status] ?? status} · ${rooms[index]} → 草坪垃圾桶'),
          if (status != 'assigned')
            FilledButton.tonalIcon(
              onPressed:
                  loading ||
                      sending ||
                      error != null ||
                      (!queued &&
                          (!online ||
                              car['online'] != true ||
                              car['status'] == 'failed'))
                  ? null
                  : () => schedule(id, cancel: queued),
              icon: Icon(queued ? Icons.close : Icons.route),
              label: Text(queued ? '取消 $id 待辦' : '選擇房間並派車 · $id'),
            ),
          if (busy && !online) const Text('等待垃圾桶連線'),
        ],
      ),
    );
  }

  @override
  void dispose() {
    timer?.cancel();
    client.close();
    user.dispose();
    password.dispose();
    super.dispose();
  }

  Future<void> login() async {
    if (loading) return;
    if (widget.clientId.isEmpty || !widget.api.startsWith('https://')) {
      setState(() => error = '請檢查 API_URL 和 CLIENT_ID');
      return;
    }
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final response = await client
          .post(
            Uri.https('cognito-idp.$_region.amazonaws.com', '/'),
            headers: {
              'Content-Type': 'application/x-amz-json-1.1',
              'X-Amz-Target': 'AWSCognitoIdentityProviderService.InitiateAuth',
            },
            body: jsonEncode({
              'ClientId': widget.clientId,
              'AuthFlow': 'USER_PASSWORD_AUTH',
              'AuthParameters': {
                'USERNAME': user.text.trim(),
                'PASSWORD': password.text,
              },
            }),
          )
          .timeout(const Duration(seconds: 10));
      if (!mounted) return;
      final data = jsonDecode(response.body);
      token = data['AuthenticationResult']?['AccessToken'] as String?;
      if (token == null) {
        error = '登入失敗，請確認帳號、密碼和永久密碼設定';
      }
    } catch (_) {
      if (mounted) error = '無法連線至 Cognito，請檢查網路和區域';
    } finally {
      if (mounted) {
        password.clear();
        setState(() => loading = false);
      }
    }
    if (mounted && token != null) {
      timer = Timer.periodic(const Duration(seconds: 5), (_) => refresh());
      await refresh();
    }
  }

  void logout([String? reason]) {
    timer?.cancel();
    session++;
    setState(() {
      token = null;
      bins = null;
      sending = false;
      car = {};
      requests = [];
      error = reason;
      loading = false;
    });
  }

  Future<void> refresh() async {
    if (loading || token == null) return;
    final current = session;
    setState(() => loading = true);
    try {
      final responses = await Future.wait([
        for (final path in ['bins', 'vehicle', 'requests']) call('GET', path),
      ]).timeout(const Duration(seconds: 8));
      if (!mounted || current != session) return;
      if (responses.any((r) => r.statusCode == 401 || r.statusCode == 403)) {
        logout('登入已失效，請重新登入');
        return;
      }
      if (responses.any((r) => r.statusCode != 200)) {
        throw const FormatException();
      }
      final data = responses
          .map((r) => jsonDecode(utf8.decode(r.bodyBytes)))
          .toList();
      bins = List<RecordMap>.from(data[0]['bins']);
      car = data[1];
      requests = List<RecordMap>.from(data[2]['requests']);
      error = null;
    } catch (_) {
      if (mounted && current == session) error = '更新失敗，資料可能過期。稍後自動重試';
    } finally {
      if (mounted && current == session) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 460),
          child: ListView(
            padding: const EdgeInsets.all(20),
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      token == null ? '智慧清運' : '住宅清運排程',
                      style: const TextStyle(
                        fontSize: 26,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                  if (token != null) ...[
                    IconButton(
                      tooltip: '重新整理',
                      onPressed: loading ? null : refresh,
                      icon: const Icon(Icons.refresh),
                    ),
                    IconButton(
                      tooltip: '登出',
                      onPressed: () => logout(),
                      icon: const Icon(Icons.logout),
                    ),
                  ],
                ],
              ),
              const SizedBox(height: 12),
              if (loading) const LinearProgressIndicator(),
              if (error != null)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  child: Text(
                    error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                ),
              if (token == null) ...[
                const SizedBox(height: 28),
                const Text('登入以查看桶況與安排清運'),
                TextField(
                  controller: user,
                  decoration: const InputDecoration(labelText: '使用者名稱'),
                  autocorrect: false,
                ),
                TextField(
                  controller: password,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: '密碼'),
                  onSubmitted: (_) => login(),
                ),
                const SizedBox(height: 24),
                FilledButton(
                  onPressed: loading ? null : login,
                  child: const Text('登入'),
                ),
              ] else ...[
                const Text('AWS 即時監測  ·  每 5 秒更新'),
                const SizedBox(height: 16),
                if (car.isNotEmpty)
                  Text(
                    'car01 · ${error != null
                        ? "資料過期"
                        : car["online"] == true
                        ? (phases[car["status"]] ?? car["status"])
                        : "未連線"} ${car["target"] ?? ""}',
                    style: Theme.of(context).textTheme.titleMedium,
                  ),
                if (car['battery_level'] case final num level)
                  Text(
                    '電量 ${level.toStringAsFixed(1)}% ${error != null || car["online"] != true
                        ? "· 上次回報"
                        : car["charging"] == true
                        ? "· 充電中"
                        : ""}${level < 20 ? " · 未達 20%，暫停派車" : ""}',
                  ),
                const Text('每趟清運一桶，滿 95% 自動排程。'),
                const SizedBox(height: 12),
                for (final bin in bins ?? <RecordMap>[]) ...[
                  Reading(bin, stale: error != null),
                  controls(bin['device_id'], bin['online'] == true),
                ],
              ],
            ],
          ),
        ),
      ),
    ),
  );
}

class Reading extends StatelessWidget {
  const Reading(this.bin, {required this.stale, super.key});
  final Map<String, dynamic> bin;
  final bool stale;
  @override
  Widget build(BuildContext context) {
    final fill = bin['fill_level'] as num?;
    final distance = bin['distance_cm'] as num?;
    final time = DateTime.tryParse(bin['updated_at'] ?? '')?.toLocal();
    final online = !stale && bin['online'] == true && fill != null;
    final full = bin['status'] == 'full';
    final color = !online
        ? Colors.blueGrey
        : full
        ? const Color(0xffb74715)
        : Theme.of(context).colorScheme.primary;
    final status = stale
        ? '資料過期'
        : time == null
        ? '尚未回報'
        : !online
        ? '離線 · 上次讀值'
        : full
        ? '線上 · 需要清運'
        : '線上 · 容量正常';
    return Container(
      padding: const EdgeInsets.all(20),
      margin: const EdgeInsets.only(bottom: 16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(22),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.delete_outline_rounded, color: color),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  bin['device_id'],
                  style: const TextStyle(
                    fontSize: 20,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
              Text(
                fill == null ? '—' : '${fill.round()}%',
                style: TextStyle(
                  color: color,
                  fontSize: 26,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          LinearProgressIndicator(
            value: (fill ?? 0) / 100,
            minHeight: 10,
            borderRadius: BorderRadius.circular(8),
            color: color,
            backgroundColor: color.withValues(alpha: 0.1),
          ),
          const SizedBox(height: 12),
          Text(
            status,
            style: TextStyle(color: color, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          Text(
            '超音波距離  ${distance == null ? "—" : "${distance.toStringAsFixed(1)} cm"}',
          ),
          if (time != null)
            Text(
              '更新於 ${time.toString().split(".").first}',
              style: const TextStyle(fontSize: 13),
            ),
        ],
      ),
    );
  }
}
