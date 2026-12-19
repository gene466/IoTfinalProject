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
      error = reason;
      loading = false;
    });
  }

  Future<void> refresh() async {
    if (loading || token == null) return;
    final current = session;
    setState(() => loading = true);
    try {
      final response = await client
          .get(
            Uri.parse('${widget.api}/bins'),
            headers: {'Authorization': 'Bearer $token'},
          )
          .timeout(const Duration(seconds: 8));
      if (!mounted || current != session) return;
      if (response.statusCode == 401 || response.statusCode == 403) {
        logout('登入已失效，請重新登入');
        return;
      }
      if (response.statusCode != 200) throw const FormatException();
      bins = List<Map<String, dynamic>>.from(jsonDecode(response.body)['bins']);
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
                      token == null ? '智慧清運' : '垃圾桶總覽',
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
                const Text('登入以查看雲端量測資料'),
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
                for (final bin in bins ?? <Map<String, dynamic>>[])
                  Reading(bin, stale: error != null),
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
