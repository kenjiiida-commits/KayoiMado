// かよい窓 スマホ版（v0.8 最小版）
//
// スマホの Syncthing-Fork の前に立つ、日本語の窓口です。
// 同期そのものは Syncthing-Fork に任せて、この アプリは Syncthing の REST API を呼ぶだけ。
//
//   ・届いた「フォルダの共有の誘い」を［受け入れる］だけで、保存先を自動で決める
//   ・つながりたがっている機器を受け入れる
//   ・つないでいる機器と、同期しているフォルダのようすを日本語で表示
//
// MIT License — 作者：飯田顕治（Kenji Iida）

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:shared_preferences/shared_preferences.dart';

const appVersion = '0.9.1';
const phoneRoot = '/storage/emulated/0';
const orange = Color(0xFFE8833A);

void main() => runApp(const KayoiApp());

class KayoiApp extends StatelessWidget {
  const KayoiApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'かよい窓',
      debugShowCheckedModeBanner: false,
      locale: const Locale('ja'),
      supportedLocales: const [Locale('ja'), Locale('en')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: orange),
        useMaterial3: true,
      ),
      home: const StartPage(),
    );
  }
}

// ---------------------------------------------------------------- Syncthing

class StError implements Exception {
  StError(this.message);
  final String message;
  @override
  String toString() => message;
}

class StClient {
  StClient(this.base, this.apiKey) {
    _http.connectionTimeout = const Duration(seconds: 5);
    // Syncthing-Fork の画面は、自分で作った証明書の https。
    // このスマホの中（127.0.0.1）にだけ、証明書の確認を省いてつなぐ。
    _http.badCertificateCallback =
        (cert, host, port) => host == '127.0.0.1' || host == 'localhost';
  }

  final String base; // 例：https://127.0.0.1:8384
  final String apiKey;
  final HttpClient _http = HttpClient();

  Future<dynamic> req(String method, String path, [Object? body]) async {
    final HttpClientRequest r;
    try {
      r = await _http
          .openUrl(method, Uri.parse(base + path))
          .timeout(const Duration(seconds: 8));
    } on Exception {
      throw StError('Syncthing-Fork につながりません。Syncthing-Fork が動いているか確かめてください。');
    }
    r.headers.set('X-API-Key', apiKey);
    if (body != null) {
      r.headers.contentType = ContentType.json;
      r.add(utf8.encode(jsonEncode(body)));
    }
    final HttpClientResponse res;
    try {
      res = await r.close().timeout(const Duration(seconds: 15));
    } on Exception {
      throw StError('Syncthing-Fork から返事がありません。');
    }
    final text = await res.transform(utf8.decoder).join();
    if (res.statusCode == 401 || res.statusCode == 403) {
      throw StError('合言葉（API キー）がちがうようです。設定から入れ直してください。');
    }
    if (res.statusCode >= 400) {
      throw StError('Syncthing からエラーが返りました（${res.statusCode}）：$text');
    }
    if (text.isEmpty) return null;
    try {
      return jsonDecode(text);
    } on FormatException {
      return text;
    }
  }

  Future<dynamic> get(String path) => req('GET', path);

  /// https と http の両方を試して、つながるほうを返す
  static Future<StClient> find(String hostPort, String key) async {
    StError? last;
    for (final scheme in ['https', 'http']) {
      final c = StClient('$scheme://$hostPort', key);
      try {
        await c.get('/rest/system/ping');
        return c;
      } on StError catch (e) {
        last = e;
        if (e.message.contains('API キー')) rethrow;
      }
    }
    throw last ?? StError('つながりません');
  }

  Future<Snapshot> snapshot() async {
    final status = await get('/rest/system/status') as Map<String, dynamic>;
    final myId = status['myID'] as String? ?? '';
    final devices = (await get('/rest/config/devices') as List).cast<Map<String, dynamic>>();
    final folders = (await get('/rest/config/folders') as List).cast<Map<String, dynamic>>();
    final conns = ((await get('/rest/system/connections')
                as Map<String, dynamic>)['connections'] as Map<String, dynamic>?) ??
        {};
    final pendDev = (await get('/rest/cluster/pending/devices') as Map<String, dynamic>?) ?? {};
    final pendFol = (await get('/rest/cluster/pending/folders') as Map<String, dynamic>?) ?? {};

    final names = <String, String>{};
    for (final d in devices) {
      names[d['deviceID'] as String] = (d['name'] as String?)?.isNotEmpty == true
          ? d['name'] as String
          : (d['deviceID'] as String).substring(0, 7);
    }
    final snap = Snapshot(myId: myId, myName: names[myId] ?? 'このスマホ');
    for (final d in devices) {
      final id = d['deviceID'] as String;
      if (id == myId) continue;
      final c = conns[id] as Map<String, dynamic>?;
      snap.devices.add(DeviceInfo(
        id: id,
        name: names[id]!,
        connected: c?['connected'] == true,
        paused: d['paused'] == true,
      ));
    }
    for (final f in folders) {
      final id = f['id'] as String;
      String state = '';
      int need = 0;
      try {
        final s = await get('/rest/db/status?folder=${Uri.encodeQueryComponent(id)}')
            as Map<String, dynamic>;
        state = s['state'] as String? ?? '';
        need = (s['needFiles'] as num?)?.toInt() ?? 0;
      } on StError {
        state = 'error';
      }
      final shared = ((f['devices'] as List?) ?? [])
          .map((e) => (e as Map<String, dynamic>)['deviceID'] as String)
          .where((e) => e != myId)
          .map((e) => names[e] ?? e.substring(0, 7))
          .toList();
      snap.folders.add(FolderInfo(
        id: id,
        label: (f['label'] as String?)?.isNotEmpty == true ? f['label'] as String : id,
        path: f['path'] as String? ?? '',
        type: f['type'] as String? ?? 'sendreceive',
        paused: f['paused'] == true,
        state: state,
        needFiles: need,
        sharedWith: shared,
      ));
    }
    pendDev.forEach((id, v) {
      final m = v as Map<String, dynamic>;
      snap.pendingDevices.add(PendingDevice(
        id: id,
        name: (m['name'] as String?) ?? '',
        address: (m['address'] as String?) ?? '',
      ));
    });
    pendFol.forEach((fid, v) {
      final offered = ((v as Map<String, dynamic>)['offeredBy'] as Map<String, dynamic>?) ?? {};
      offered.forEach((dev, info) {
        final m = info as Map<String, dynamic>;
        snap.pendingFolders.add(PendingFolder(
          folderId: fid,
          label: (m['label'] as String?)?.isNotEmpty == true ? m['label'] as String : fid,
          deviceId: dev,
          deviceName: names[dev] ?? dev.substring(0, 7),
        ));
      });
    });
    return snap;
  }

  Future<void> acceptFolder(PendingFolder p, String path, String type) async {
    final defaults =
        Map<String, dynamic>.from(await get('/rest/config/defaults/folder') as Map);
    final devs = ((defaults['devices'] as List?) ?? [])
        .map((e) => Map<String, dynamic>.from(e as Map))
        .toList();
    if (!devs.any((d) => d['deviceID'] == p.deviceId)) {
      devs.add({'deviceID': p.deviceId, 'introducedBy': '', 'encryptionPassword': ''});
    }
    defaults
      ..['id'] = p.folderId
      ..['label'] = p.label
      ..['path'] = path
      ..['type'] = type
      ..['devices'] = devs;
    await req('POST', '/rest/config/folders', defaults);
  }

  /// カメラのフォルダを「送信のみ」でパソコンと共有する
  Future<void> shareCamera(String myName, String pcId) async {
    final defaults =
        Map<String, dynamic>.from(await get('/rest/config/defaults/folder') as Map);
    final devs = ((defaults['devices'] as List?) ?? [])
        .map((e) => Map<String, dynamic>.from(e as Map))
        .toList();
    if (!devs.any((d) => d['deviceID'] == pcId)) {
      devs.add({'deviceID': pcId, 'introducedBy': '', 'encryptionPassword': ''});
    }
    defaults
      ..['id'] = newFolderId('r') // パソコンは「受け取るだけ」で受け入れるとよい
      ..['label'] = 'スマホの写真（$myName）'
      ..['path'] = cameraPath
      ..['type'] = 'sendonly'
      ..['devices'] = devs;
    await req('POST', '/rest/config/folders', defaults);
  }

  Future<void> ignoreFolder(PendingFolder p) => req(
      'DELETE',
      '/rest/cluster/pending/folders?folder=${Uri.encodeQueryComponent(p.folderId)}'
          '&device=${Uri.encodeQueryComponent(p.deviceId)}');

  Future<void> acceptDevice(PendingDevice p, String name) async {
    final d = Map<String, dynamic>.from(await get('/rest/config/defaults/device') as Map);
    d
      ..['deviceID'] = p.id
      ..['name'] = name;
    if ((d['addresses'] as List?)?.isEmpty ?? true) d['addresses'] = ['dynamic'];
    await req('POST', '/rest/config/devices', d);
  }

  Future<void> ignoreDevice(PendingDevice p) =>
      req('DELETE', '/rest/cluster/pending/devices?device=${Uri.encodeQueryComponent(p.id)}');
}

class Snapshot {
  Snapshot({required this.myId, required this.myName});
  final String myId;
  final String myName;
  final devices = <DeviceInfo>[];
  final folders = <FolderInfo>[];
  final pendingDevices = <PendingDevice>[];
  final pendingFolders = <PendingFolder>[];
}

class DeviceInfo {
  DeviceInfo({required this.id, required this.name, required this.connected, required this.paused});
  final String id, name;
  final bool connected, paused;
}

class FolderInfo {
  FolderInfo({
    required this.id,
    required this.label,
    required this.path,
    required this.type,
    required this.paused,
    required this.state,
    required this.needFiles,
    required this.sharedWith,
  });
  final String id, label, path, type, state;
  final bool paused;
  final int needFiles;
  final List<String> sharedWith;
}

class PendingDevice {
  PendingDevice({required this.id, required this.name, required this.address});
  final String id, name, address;
}

class PendingFolder {
  PendingFolder(
      {required this.folderId, required this.label, required this.deviceId, required this.deviceName});
  final String folderId, label, deviceId, deviceName;
}

const stateText = {
  'idle': '✔ 同期済み',
  'scanning': '🔍 中身を調べています',
  'scan-waiting': '⏳ 調べる順番待ち',
  'syncing': '🔄 同期中',
  'sync-preparing': '🔄 同期の準備中',
  'sync-waiting': '⏳ 同期の順番待ち',
  'cleaning': '🧹 片付け中',
  'error': '⚠ エラー',
  'stopped': '⚠ 止まっています',
  '': '？ わかりません',
};

const typeText = {
  'sendreceive': '⇄ 送受信（両方向）',
  'receiveonly': '← 受信のみ（パソコンから受け取るだけ）',
  'sendonly': '→ 送信のみ（パソコンへ送るだけ）',
  'receiveencrypted': '🔒 暗号化して預かる',
};

/// 向きの目印（パソコンのかよい窓と同じ決まり）
///   kayoi-r-… 受け入れる側は「受信のみ」 / kayoi-s-… 「送信のみ」 / kayoi-b-… 「送受信」
String? hintedType(String folderId) {
  final p = folderId.split('-');
  if (p.length >= 3 && p[0] == 'kayoi') {
    return const {'r': 'receiveonly', 's': 'sendonly', 'b': 'sendreceive'}[p[1]];
  }
  return null;
}

String newFolderId(String hint) {
  const chars = 'abcdefghijklmnopqrstuvwxyz0123456789';
  final r = Random.secure();
  String part() => List.generate(5, (_) => chars[r.nextInt(chars.length)]).join();
  return 'kayoi-$hint-${part()}-${part()}';
}

const cameraPath = '$phoneRoot/DCIM/Camera';

String phonePath(String label) {
  var safe = label.split('').map((c) => '/\\:*?"<>|'.contains(c) ? '_' : c).join().trim();
  if (safe.isEmpty) safe = 'フォルダ';
  return '$phoneRoot/$safe';
}

// ---------------------------------------------------------------- 設定の保存

class Prefs {
  static const _keyKey = 'apiKey';
  static const _hostKey = 'hostPort';
  static const defaultHost = '127.0.0.1:8384';

  static Future<(String, String)> load() async {
    final p = await SharedPreferences.getInstance();
    return (p.getString(_keyKey) ?? '', p.getString(_hostKey) ?? defaultHost);
  }

  static Future<void> save(String key, String host) async {
    final p = await SharedPreferences.getInstance();
    await p.setString(_keyKey, key);
    await p.setString(_hostKey, host);
  }
}

// ---------------------------------------------------------------- 最初の画面

class StartPage extends StatefulWidget {
  const StartPage({super.key});
  @override
  State<StartPage> createState() => _StartPageState();
}

class _StartPageState extends State<StartPage> {
  @override
  void initState() {
    super.initState();
    _go();
  }

  Future<void> _go() async {
    final (key, host) = await Prefs.load();
    if (!mounted) return;
    if (key.isEmpty) {
      Navigator.of(context).pushReplacement(
          MaterialPageRoute(builder: (_) => const SetupPage(firstTime: true)));
    } else {
      Navigator.of(context)
          .pushReplacement(MaterialPageRoute(builder: (_) => HomePage(apiKey: key, host: host)));
    }
  }

  @override
  Widget build(BuildContext context) =>
      const Scaffold(body: Center(child: CircularProgressIndicator()));
}

// ---------------------------------------------------------------- 合言葉の設定

class SetupPage extends StatefulWidget {
  const SetupPage({super.key, this.firstTime = false});
  final bool firstTime;
  @override
  State<SetupPage> createState() => _SetupPageState();
}

class _SetupPageState extends State<SetupPage> {
  final _key = TextEditingController();
  final _host = TextEditingController(text: Prefs.defaultHost);
  String _msg = '';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    Prefs.load().then((v) {
      if (!mounted) return;
      setState(() {
        _key.text = v.$1;
        _host.text = v.$2;
      });
    });
  }

  Future<void> _paste() async {
    final d = await Clipboard.getData(Clipboard.kTextPlain);
    final t = d?.text?.trim() ?? '';
    if (t.isNotEmpty) setState(() => _key.text = t);
  }

  Future<void> _try() async {
    final key = _key.text.trim();
    final host = _host.text.trim().replaceFirst(RegExp(r'^https?://'), '');
    if (key.isEmpty) {
      setState(() => _msg = '合言葉（API キー）を入れてください。');
      return;
    }
    setState(() {
      _busy = true;
      _msg = 'つないでいます…';
    });
    try {
      await StClient.find(host, key);
      await Prefs.save(key, host);
      if (!mounted) return;
      Navigator.of(context).pushAndRemoveUntil(
          MaterialPageRoute(builder: (_) => HomePage(apiKey: key, host: host)), (_) => false);
    } on StError catch (e) {
      setState(() => _msg = '⚠ ${e.message}');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(widget.firstTime ? 'かよい窓へようこそ' : 'つなぎ方の設定')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          const Text(
            'かよい窓は、このスマホの Syncthing-Fork と話して、同期をかんたんにするアプリです。'
            'はじめに 1 回だけ、Syncthing-Fork の「合言葉（API キー）」を教えてください。',
            style: TextStyle(fontSize: 16),
          ),
          const SizedBox(height: 12),
          const Card(
            child: Padding(
              padding: EdgeInsets.all(12),
              child: Text(
                '合言葉の調べ方\n'
                '1. Syncthing-Fork を開く\n'
                '2. 左上のメニュー（≡）から「Web GUI」を開く\n'
                '3. 右上の「操作」→「設定」を開く\n'
                '4. 「GUI」のタブにある「API キー」を長押ししてコピー\n'
                '5. かよい窓に戻って［📋 貼り付け］を押す\n\n'
                '（Syncthing-Fork の版によって、項目の場所や名前が少しちがうことがあります）',
                style: TextStyle(height: 1.5),
              ),
            ),
          ),
          const SizedBox(height: 12),
          TextField(
            controller: _key,
            decoration: const InputDecoration(
                labelText: '合言葉（API キー）', border: OutlineInputBorder()),
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: _paste,
            icon: const Icon(Icons.content_paste),
            label: const Text('📋 貼り付け'),
          ),
          const SizedBox(height: 16),
          ExpansionTile(
            title: const Text('くわしい設定（ふつうは変えなくて大丈夫）'),
            children: [
              TextField(
                controller: _host,
                decoration: const InputDecoration(
                    labelText: 'Syncthing の場所', border: OutlineInputBorder()),
              ),
              const SizedBox(height: 8),
            ],
          ),
          const SizedBox(height: 16),
          FilledButton(
            onPressed: _busy ? null : _try,
            child: const Padding(
              padding: EdgeInsets.all(12),
              child: Text('つないでみる', style: TextStyle(fontSize: 18)),
            ),
          ),
          const SizedBox(height: 12),
          Text(_msg, style: const TextStyle(fontSize: 15)),
        ],
      ),
    );
  }
}

// ---------------------------------------------------------------- ようす

class HomePage extends StatefulWidget {
  const HomePage({super.key, required this.apiKey, required this.host});
  final String apiKey, host;
  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> with WidgetsBindingObserver {
  StClient? _client;
  Snapshot? _snap;
  String? _error;
  bool _loading = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _refresh();
    _timer = Timer.periodic(const Duration(seconds: 5), (_) => _refresh());
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // 画面に出ているときだけ 5 秒ごとに見に行く（電池を守る）
    if (state == AppLifecycleState.resumed) {
      _timer ??= Timer.periodic(const Duration(seconds: 5), (_) => _refresh());
      _refresh();
    } else if (state == AppLifecycleState.paused) {
      _timer?.cancel();
      _timer = null;
    }
  }

  Future<void> _refresh() async {
    if (_loading) return;
    _loading = true;
    try {
      _client ??= await StClient.find(widget.host, widget.apiKey);
      final s = await _client!.snapshot();
      if (!mounted) return;
      setState(() {
        _snap = s;
        _error = null;
      });
    } on StError catch (e) {
      _client = null;
      if (mounted) setState(() => _error = e.message);
    } finally {
      _loading = false;
    }
  }

  void _toast(String t) =>
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(t)));

  Future<void> _acceptFolder(PendingFolder p) async {
    final r = await showModalBottomSheet<(String, String)>(
      context: context,
      isScrollControlled: true,
      builder: (_) => AcceptFolderSheet(p: p),
    );
    if (r == null || _client == null) return;
    try {
      await _client!.acceptFolder(p, r.$1, r.$2);
      _toast('「${p.label}」を受け入れました。同期が始まります');
    } on StError catch (e) {
      _toast(e.message);
    }
    _refresh();
  }

  Future<void> _shareCamera(Snapshot s) async {
    var pcId = s.devices.first.id;
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, set) => AlertDialog(
          title: const Text('📷 カメラの写真をパソコンに集める'),
          content: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('カメラのフォルダ（DCIM/Camera）を「送信のみ」で共有します。\n\n'
                  '⚠ スマホで写真を消すと、ふつうはパソコンの写真も消えます。'
                  'パソコンのかよい窓で受け入れるときに「🛡 相手が消しても、このPCには残す」に'
                  'チェックが入っていれば、パソコンには残ります（v0.9.1 から最初から入っています）。\n\n送り先：'),
              for (final d in s.devices)
                RadioListTile<String>(
                  value: d.id,
                  groupValue: pcId,
                  onChanged: (v) => set(() => pcId = v!),
                  title: Text(d.name),
                ),
              const Text('このあとパソコンのかよい窓に誘いが届くので、［受け入れる］を押してください。',
                  style: TextStyle(color: Colors.grey)),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c), child: const Text('やめる')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('設定する')),
          ],
        ),
      ),
    );
    if (ok != true || _client == null) return;
    try {
      await _client!.shareCamera(s.myName, pcId);
      _toast('設定しました。パソコンのかよい窓で［受け入れる］を押してください');
    } on StError catch (e) {
      _toast(e.message);
    }
    _refresh();
  }

  Future<void> _ignoreFolder(PendingFolder p) async {
    try {
      await _client?.ignoreFolder(p);
      _toast('誘いを断りました（また誘われると表示されます）');
    } on StError catch (e) {
      _toast(e.message);
    }
    _refresh();
  }

  Future<void> _acceptDevice(PendingDevice p) async {
    final ctl = TextEditingController(text: p.name.isNotEmpty ? p.name : '自宅のパソコン');
    final name = await showDialog<String>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('機器を受け入れる'),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          Text('ID：${p.id.substring(0, 7)}…\n${p.address}'),
          const SizedBox(height: 12),
          TextField(
            controller: ctl,
            decoration: const InputDecoration(labelText: 'この機器の名前', border: OutlineInputBorder()),
          ),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('やめる')),
          FilledButton(
              onPressed: () => Navigator.pop(c, ctl.text.trim()), child: const Text('受け入れる')),
        ],
      ),
    );
    if (name == null || name.isEmpty || _client == null) return;
    try {
      await _client!.acceptDevice(p, name);
      _toast('「$name」を登録しました。フォルダの誘いが届いたら、ここに出ます');
    } on StError catch (e) {
      _toast(e.message);
    }
    _refresh();
  }

  Future<void> _ignoreDevice(PendingDevice p) async {
    try {
      await _client?.ignoreDevice(p);
    } on StError catch (e) {
      _toast(e.message);
    }
    _refresh();
  }

  @override
  Widget build(BuildContext context) {
    final s = _snap;
    return Scaffold(
      appBar: AppBar(
        title: const Text('かよい窓'),
        actions: [
          IconButton(onPressed: _refresh, icon: const Icon(Icons.refresh), tooltip: '今すぐ更新'),
          IconButton(
            icon: const Icon(Icons.settings),
            tooltip: 'つなぎ方の設定',
            onPressed: () => Navigator.of(context)
                .push(MaterialPageRoute(builder: (_) => const SetupPage())),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.all(12),
          children: [
            if (_error != null) _errorCard(_error!),
            if (s == null && _error == null)
              const Padding(
                padding: EdgeInsets.all(32),
                child: Center(child: CircularProgressIndicator()),
              ),
            if (s != null) ..._body(s),
            const SizedBox(height: 24),
            Center(
              child: Text('かよい窓 スマホ版 v$appVersion',
                  style: TextStyle(color: Colors.grey.shade600)),
            ),
          ],
        ),
      ),
    );
  }

  Widget _errorCard(String msg) => Card(
        color: Colors.red.shade50,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Text(
            '⚠ $msg\n\nSyncthing-Fork を開いて動かしてから、画面を下に引っぱって更新してください。',
            style: const TextStyle(fontSize: 15, height: 1.5),
          ),
        ),
      );

  List<Widget> _body(Snapshot s) {
    final w = <Widget>[];
    final online = s.devices.where((d) => d.connected).length;
    w.add(Card(
      child: ListTile(
        leading: const Icon(Icons.phone_android, size: 36, color: orange),
        title: Text(s.myName, style: const TextStyle(fontWeight: FontWeight.bold)),
        subtitle: Text(online > 0
            ? '🟢 $online 台とつながっています'
            : s.devices.isEmpty
                ? 'まだ機器を登録していません。パソコンのかよい窓の「受付モード」から始めましょう'
                : '⚪ どの機器ともつながっていません（同じ Wi-Fi にいますか？）'),
      ),
    ));

    if (s.pendingDevices.isNotEmpty) {
      w.add(_heading('📱 つながりたがっている機器'));
      for (final p in s.pendingDevices) {
        w.add(Card(
          color: Colors.orange.shade50,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(p.name.isNotEmpty ? p.name : '名前のない機器',
                  style: const TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
              Text('${p.id.substring(0, 7)}…  ${p.address}'),
              const SizedBox(height: 8),
              Row(children: [
                FilledButton(onPressed: () => _acceptDevice(p), child: const Text('✔ 受け入れる')),
                const SizedBox(width: 8),
                TextButton(onPressed: () => _ignoreDevice(p), child: const Text('今回は断る')),
              ]),
            ]),
          ),
        ));
      }
    }

    if (s.pendingFolders.isNotEmpty) {
      w.add(_heading('📬 フォルダの共有の誘い'));
      for (final p in s.pendingFolders) {
        w.add(Card(
          color: Colors.orange.shade50,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('📁 ${p.label}',
                  style: const TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
              Text('${p.deviceName} から'),
              Text('保存先：${phonePath(p.label)}', style: TextStyle(color: Colors.grey.shade700)),
              const SizedBox(height: 8),
              Row(children: [
                FilledButton(onPressed: () => _acceptFolder(p), child: const Text('✔ 受け入れる')),
                const SizedBox(width: 8),
                TextButton(onPressed: () => _ignoreFolder(p), child: const Text('今回は断る')),
              ]),
            ]),
          ),
        ));
      }
    }

    final pcs = s.devices.toList();
    final hasCamera = s.folders.any((f) => f.path.replaceAll(RegExp(r'/+$'), '') == cameraPath);
    w.add(_heading('🧰 べんりなこと'));
    w.add(Card(
      child: ListTile(
        leading: const Text('📷', style: TextStyle(fontSize: 28)),
        title: const Text('カメラの写真をパソコンに集める'),
        subtitle: Text(hasCamera
            ? '✔ 設定ずみです（下の「同期しているフォルダ」にあります）'
            : 'ボタン 1 つで、撮った写真がパソコンに届くようにします'),
        trailing: hasCamera || pcs.isEmpty
            ? null
            : FilledButton(onPressed: () => _shareCamera(s), child: const Text('設定する')),
      ),
    ));
    w.add(Card(
      child: ExpansionTile(
        leading: const Text('📤', style: TextStyle(fontSize: 28)),
        title: const Text('スマホからパソコンへ送るには'),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        expandedCrossAxisAlignment: CrossAxisAlignment.start,
        children: const [
          Text(
            '1. 写真やファイルのアプリで、送りたいものを選んで［共有］を押す\n'
            '2. 一覧から「Syncthing」を選ぶ\n'
            '3. 送り先のフォルダ（パソコンと共有しているもの）を選ぶ\n\n'
            '容量を空けるために写真を消すのは、下のフォルダが「✔ 同期済み」になってからにしてください。\n'
            'パソコンに届くと、パソコンのかよい窓が知らせてくれます。\n'
            '（Syncthing-Fork の版によって、名前が少しちがうことがあります）',
            style: TextStyle(height: 1.6),
          ),
        ],
      ),
    ));

    w.add(_heading('🖥 つないでいる機器'));
    if (s.devices.isEmpty) {
      w.add(const Padding(
        padding: EdgeInsets.all(8),
        child: Text('まだありません。'),
      ));
    }
    for (final d in s.devices) {
      w.add(Card(
        child: ListTile(
          leading: Text(d.paused ? '⏸' : (d.connected ? '🟢' : '⚪'),
              style: const TextStyle(fontSize: 22)),
          title: Text(d.name),
          subtitle: Text(d.paused ? '一時停止中' : (d.connected ? 'つながっています' : 'つながっていません')),
        ),
      ));
    }

    w.add(_heading('📁 同期しているフォルダ'));
    if (s.folders.isEmpty) {
      w.add(const Padding(
        padding: EdgeInsets.all(8),
        child: Text('まだありません。パソコンから誘われると、上の「フォルダの共有の誘い」に出ます。'),
      ));
    }
    for (final f in s.folders) {
      var st = f.paused ? '⏸ 一時停止中' : (stateText[f.state] ?? f.state);
      if (f.needFiles > 0 && !f.paused) st += '（あと ${f.needFiles} 件）';
      w.add(Card(
        child: ListTile(
          title: Text(f.label, style: const TextStyle(fontWeight: FontWeight.bold)),
          subtitle: Text('$st\n${typeText[f.type] ?? f.type}\n'
              '相手：${f.sharedWith.isEmpty ? 'なし' : f.sharedWith.join('、')}\n${f.path}'),
          isThreeLine: true,
          trailing: IconButton(
            icon: const Icon(Icons.copy),
            tooltip: '場所をコピー',
            onPressed: () {
              Clipboard.setData(ClipboardData(text: f.path));
              _toast('場所をコピーしました');
            },
          ),
        ),
      ));
    }
    return w;
  }

  Widget _heading(String t) => Padding(
        padding: const EdgeInsets.fromLTRB(4, 20, 4, 6),
        child: Text(t, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
      );
}

// ---------------------------------------------------------------- 誘いの受け入れ

class AcceptFolderSheet extends StatefulWidget {
  const AcceptFolderSheet({super.key, required this.p});
  final PendingFolder p;
  @override
  State<AcceptFolderSheet> createState() => _AcceptFolderSheetState();
}

class _AcceptFolderSheetState extends State<AcceptFolderSheet> {
  late final TextEditingController _path = TextEditingController(text: phonePath(widget.p.label));
  late String _type = hintedType(widget.p.folderId) ?? 'sendreceive';
  late final bool _hinted = hintedType(widget.p.folderId) != null;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.only(
          left: 16, right: 16, top: 16, bottom: MediaQuery.of(context).viewInsets.bottom + 16),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('「${widget.p.label}」を受け入れる',
                style: const TextStyle(fontSize: 20, fontWeight: FontWeight.bold)),
            Text('${widget.p.deviceName} から'),
            const SizedBox(height: 16),
            const Text('このスマホでの保存先', style: TextStyle(fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            TextField(controller: _path, decoration: const InputDecoration(border: OutlineInputBorder())),
            const Text('ふつうはこのままで大丈夫です。',
                style: TextStyle(color: Colors.grey)),
            const SizedBox(height: 16),
            const Text('同期の向き', style: TextStyle(fontWeight: FontWeight.bold)),
            Text(
                _hinted
                    ? '✔ パソコンのかよい窓に合わせて選んでおきました。ふつうはこのままで大丈夫です。'
                    : 'パソコンのかよい窓での向きに合わせてください。',
                style: TextStyle(color: _hinted ? Colors.green.shade700 : Colors.grey)),
            for (final e in const [
              ('sendreceive', '⇄ 送受信（両方向）', 'パソコンで「両方向」のとき'),
              ('receiveonly', '← 受信のみ', 'パソコンで「送るだけ」のとき（音楽・APK・配布物など）'),
              ('sendonly', '→ 送信のみ', 'パソコンで「受け取るだけ」のとき（カメラの写真など）'),
            ])
              RadioListTile<String>(
                value: e.$1,
                groupValue: _type,
                onChanged: (v) => setState(() => _type = v!),
                title: Text(e.$2),
                subtitle: Text(e.$3),
              ),
            const SizedBox(height: 8),
            Row(mainAxisAlignment: MainAxisAlignment.end, children: [
              TextButton(onPressed: () => Navigator.pop(context), child: const Text('やめる')),
              const SizedBox(width: 8),
              FilledButton(
                onPressed: () {
                  final path = _path.text.trim();
                  if (path.isEmpty) return;
                  Navigator.pop(context, (path, _type));
                },
                child: const Text('✔ 受け入れる'),
              ),
            ]),
          ],
        ),
      ),
    );
  }
}
