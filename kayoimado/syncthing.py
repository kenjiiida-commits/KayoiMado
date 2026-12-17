"""Syncthing とやりとりする部分（画面は持たない）

Syncthing は PC の中で「REST API」という窓口を開いている。
そこに API キー（合言葉）を付けてたずねると、機器やフォルダの様子を教えてくれる。
v0.2 からは、誘いの受け入れやフォルダの作成など、設定の変更もする。
"""
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

# Syncthing の設定ファイルがありそうな場所（新しい順）
CONFIG_CANDIDATES = [
    "~/.local/state/syncthing/config.xml",   # v1.27 以降
    "~/.config/syncthing/config.xml",        # 古い版
    "~/snap/syncthing/common/.local/state/syncthing/config.xml",
    "~/snap/syncthing/common/.config/syncthing/config.xml",
    "~/.var/app/me.kozec.syncthingtk/config/syncthing/config.xml",
]


class SyncthingError(Exception):
    """画面に出すための日本語メッセージを持つエラー"""


def is_installed():
    return shutil.which("syncthing") is not None


def find_config():
    for p in CONFIG_CANDIDATES:
        path = os.path.expanduser(p)
        if os.path.isfile(path):
            return path
    return None


def read_config(path):
    """config.xml から API キーと窓口のアドレスを取り出す"""
    root = ET.parse(path).getroot()
    gui = root.find("gui")
    if gui is None:
        raise SyncthingError("Syncthing の設定ファイルに GUI の項目が見つかりません。")
    apikey = (gui.findtext("apikey") or "").strip()
    address = (gui.findtext("address") or "127.0.0.1:8384").strip()
    tls = gui.get("tls", "false").lower() == "true"
    if address.startswith("0.0.0.0"):
        address = "127.0.0.1" + address[len("0.0.0.0"):]
    if address.startswith("[::]"):
        address = "127.0.0.1" + address[len("[::]"):]
    if "://" not in address:
        address = ("https://" if tls else "http://") + address
    return apikey, address


class Client:
    def __init__(self, apikey, base_url, timeout=3):
        self.apikey = apikey
        self.base = base_url.rstrip("/")
        self.timeout = timeout

    def get(self, path):
        return self.request("GET", path)

    def request(self, method, path, body=None):
        headers = {"X-API-Key": self.apikey}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method=method)
        ctx = None
        if self.base.startswith("https://"):
            import ssl
            # Syncthing の HTTPS は自己署名なので、PC の中だけの通信として確認を省く
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=ctx) as r:
                raw = r.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise SyncthingError("Syncthing に合言葉（API キー）を断られました。")
            raise SyncthingError(f"Syncthing からエラーが返りました（{e.code}）。")
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            raise SyncthingError("Syncthing が動いていないようです。")


def start_syncthing():
    """Syncthing を起動して、次回から自動で起動するようにする。
    成功したら (True, メッセージ)、だめなら (False, メッセージ)"""
    if not is_installed():
        return False, "Syncthing が入っていません。"
    try:
        r = subprocess.run(["systemctl", "--user", "enable", "--now", "syncthing.service"],
                           capture_output=True, text=True, timeout=20)
        if r.returncode == 0:
            return True, "Syncthing を起動しました。次からはパソコンを起動すると自動で動きます。"
    except (OSError, subprocess.TimeoutExpired):
        pass
    # systemd が使えないときは、直接起動する
    try:
        subprocess.Popen(["syncthing", "serve", "--no-browser"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True, "Syncthing を起動しました（自動起動の設定はできませんでした）。"
    except OSError as e:
        return False, f"Syncthing を起動できませんでした：{e}"


def snapshot(client):
    """画面に必要な情報をまとめて集める（辞書で返す）"""
    status = client.get("/rest/system/status")
    my_id = status.get("myID", "")
    devices = client.get("/rest/config/devices")
    folders = client.get("/rest/config/folders")
    conns = client.get("/rest/system/connections").get("connections", {})
    try:
        stats = client.get("/rest/stats/device")
    except SyncthingError:
        stats = {}

    names = {d["deviceID"]: (d.get("name") or d["deviceID"][:7]) for d in devices}

    dev_rows = []
    for d in devices:
        did = d["deviceID"]
        if did == my_id:
            continue
        c = conns.get(did, {})
        dev_rows.append({
            "id": did,
            "name": names[did],
            "connected": bool(c.get("connected")),
            "paused": bool(c.get("paused") or d.get("paused")),
            "address": c.get("address", ""),
            "last_seen": (stats.get(did) or {}).get("lastSeen", ""),
        })

    folder_rows = []
    for f in folders:
        fid = f["id"]
        try:
            st = client.get("/rest/db/status?folder=" + urllib.request.quote(fid))
        except SyncthingError:
            st = {}
        shared_ids = [x["deviceID"] for x in f.get("devices", []) if x["deviceID"] != my_id]
        shared = [names.get(x, x[:7]) for x in shared_ids]
        folder_rows.append({
            "id": fid,
            "label": f.get("label") or fid,
            "path": f.get("path", ""),
            "type": f.get("type", "sendreceive"),
            "paused": bool(f.get("paused")),
            "state": st.get("state", ""),
            "error": st.get("error", ""),
            "global_bytes": st.get("globalBytes", 0),
            "need_bytes": st.get("needBytes", 0),
            "need_files": st.get("needFiles", 0),
            "global_files": st.get("globalFiles", 0),
            "shared": shared,
            "shared_ids": shared_ids,
            "versioning": (f.get("versioning") or {}).get("type", ""),
            "ignore_delete": bool(f.get("ignoreDelete")),
            "remote": {},
        })
        # 相手ごとの届け具合（v0.5）
        for did in shared_ids:
            try:
                folder_rows[-1]["remote"][did] = completion(client, fid, did)
            except SyncthingError:
                pass

    return {
        "my_id": my_id,
        "my_name": names.get(my_id, "このパソコン"),
        "version": _version(client),
        "devices": dev_rows,
        "folders": folder_rows,
        "pending": pending(client, names),
        "time": time.time(),
    }


# ───────── 届いている誘い（v0.2） ─────────

def pending(client, names):
    """まだ受け入れていない「機器の登録」と「フォルダの共有」の誘いを集める"""
    items = []
    try:
        pdev = client.get("/rest/cluster/pending/devices") or {}
    except SyncthingError:
        pdev = {}
    for did, info in pdev.items():
        items.append({
            "kind": "device",
            "device_id": did,
            "name": info.get("name") or did[:7],
            "address": info.get("address", ""),
        })
    try:
        pfol = client.get("/rest/cluster/pending/folders") or {}
    except SyncthingError:
        pfol = {}
    for fid, info in pfol.items():
        for did, offer in (info.get("offeredBy") or {}).items():
            if did not in names:
                continue  # まだ登録していない機器からの誘いは、機器を受け入れてから
            items.append({
                "kind": "folder",
                "folder_id": fid,
                "label": offer.get("label") or fid,
                "device_id": did,
                "device_name": names.get(did, did[:7]),
            })
    return items


def accept_device(client, device_id, name):
    client.request("POST", "/rest/config/devices", {"deviceID": device_id, "name": name})


def ignore_device(client, device_id):
    client.request("DELETE", "/rest/cluster/pending/devices?device=" + urllib.request.quote(device_id))


def ignore_folder(client, folder_id, device_id):
    client.request("DELETE", "/rest/cluster/pending/folders?folder="
                   + urllib.request.quote(folder_id) + "&device=" + urllib.request.quote(device_id))


def rename_device(client, device_id, name):
    client.request("PATCH", "/rest/config/devices/" + urllib.request.quote(device_id), {"name": name})


TRASHCAN = {"type": "trashcan", "params": {"cleanoutDays": "30"},
            "cleanupIntervalS": 3600, "fsPath": "", "fsType": "basic"}
NO_VERSIONING = {"type": "", "params": {}, "cleanupIntervalS": 3600, "fsPath": "", "fsType": "basic"}


def default_folder_path(label):
    """新しいフォルダの置き場所：~/かよい窓/<名前>"""
    safe = "".join("_" if c in '/\\:*?"<>|' else c for c in label).strip() or "フォルダ"
    return os.path.join(os.path.expanduser("~"), "かよい窓", safe)


def add_folder(client, folder_id, label, path, ftype, device_ids, trash=True, keep_deleted=False):
    """フォルダを作って共有する（スマホからの誘いの受け入れにも使う）

    keep_deleted：相手が消しても、こちらは消さない（Syncthing の ignoreDelete）。
    旅先でスマホの写真を消して容量を空けても、パソコンには残したいときに使う。
    """
    os.makedirs(os.path.expanduser(path), exist_ok=True)
    client.request("POST", "/rest/config/folders", {
        "id": folder_id,
        "label": label,
        "path": os.path.expanduser(path),
        "type": ftype,
        "devices": [{"deviceID": d} for d in device_ids],
        "versioning": TRASHCAN if trash else NO_VERSIONING,
        "ignoreDelete": bool(keep_deleted),
    })


# 向きの目印：フォルダ ID の頭に「受け入れる側がどの向きにするとよいか」を入れておく
#   kayoi-r-…  受け入れる側は「受け取るだけ」（こちらが送るだけのとき）
#   kayoi-s-…  受け入れる側は「送るだけ」（こちらが受け取るだけのとき）
#   kayoi-b-…  受け入れる側も「両方向」
# かよい窓スマホ版も同じ目印を読み書きする。
HINT_FOR = {"sendonly": "r", "receiveonly": "s", "sendreceive": "b"}
HINT_TYPE = {"r": "receiveonly", "s": "sendonly", "b": "sendreceive"}


def new_folder_id(ftype=None):
    """新しいフォルダ ID（向きが分かれば目印つき）"""
    import random
    import string
    chars = string.ascii_lowercase + string.digits
    body = "-".join("".join(random.choice(chars) for _ in range(5)) for _ in range(2))
    hint = HINT_FOR.get(ftype or "")
    return f"kayoi-{hint}-{body}" if hint else body


def hinted_type(folder_id):
    """フォルダ ID の目印から、受け入れる側のおすすめの向き（なければ None）"""
    parts = (folder_id or "").split("-")
    if len(parts) >= 3 and parts[0] == "kayoi":
        return HINT_TYPE.get(parts[1])
    return None


def update_folder(client, folder_id, ftype=None, device_ids=None, trash=None, label=None,
                  keep_deleted=None):
    body = {}
    if keep_deleted is not None:
        body["ignoreDelete"] = bool(keep_deleted)
    if label:
        body["label"] = label
    if ftype is not None:
        body["type"] = ftype
    if device_ids is not None:
        body["devices"] = [{"deviceID": d} for d in device_ids]
    if trash is not None:
        body["versioning"] = TRASHCAN if trash else NO_VERSIONING
    if body:
        client.request("PATCH", "/rest/config/folders/" + urllib.request.quote(folder_id), body)


def connect():
    """設定ファイルを読んで Client を作る（見つからなければ SyncthingError）"""
    path = find_config()
    if not path:
        raise SyncthingError("Syncthing の設定ファイルが見つかりません。")
    key, url = read_config(path)
    return Client(key, url)


def _version(client):
    try:
        return client.get("/rest/system/version").get("version", "")
    except SyncthingError:
        return ""


def demo_snapshot():
    """お試しモード用の作り物のデータ（何も変更しない）"""
    t = time.time()
    phase = int(t) % 20
    return {
        "my_id": "ABCDEF1-GHIJKLM-NOPQRST-UVWXYZ2-3456789-ABCDEFG-HIJKLMN-OPQRSTU",
        "my_name": "自宅のパソコン",
        "version": "v2.0.0（お試し）",
        "devices": [
            {"id": "PHONE01", "name": "自分のスマホ", "connected": True, "paused": False,
             "address": "192.168.1.23:22000", "last_seen": ""},
            {"id": "PHONE02", "name": "兄のスマホ", "connected": phase < 12, "paused": False,
             "address": "192.168.1.31:22000" if phase < 12 else "",
             "last_seen": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t - 3600))},
        ],
        "folders": [
            {"id": "photo", "label": "スマホの写真", "path": "~/かよい窓/写真", "type": "receiveonly",
             "paused": False, "state": "syncing" if phase < 8 else "idle", "error": "",
             "global_bytes": 3_200_000_000, "need_bytes": max(0, 8 - phase) * 40_000_000,
             "need_files": max(0, 8 - phase) * 12, "global_files": 1520,
             "shared": ["自分のスマホ"], "shared_ids": ["PHONE01"], "versioning": "trashcan"},
            {"id": "study", "label": "勉強資料", "path": "~/かよい窓/勉強資料", "type": "sendreceive",
             "paused": False, "state": "idle", "error": "",
             "global_bytes": 420_000_000, "need_bytes": 0, "need_files": 0, "global_files": 210,
             "shared": ["自分のスマホ", "兄のスマホ"], "shared_ids": ["PHONE01", "PHONE02"],
             "versioning": "trashcan"},
            {"id": "music", "label": "音楽（PYAMP）", "path": "~/Music", "type": "sendonly",
             "paused": False, "state": "idle", "error": "",
             "global_bytes": 12_500_000_000, "need_bytes": 0, "need_files": 0, "global_files": 3011,
             "shared": ["自分のスマホ"], "shared_ids": ["PHONE01"], "versioning": ""},
            {"id": "ani", "label": "兄とのおくりもの", "path": "~/かよい窓/兄とのおくりもの",
             "type": "sendreceive", "paused": False, "state": "idle", "error": "",
             "global_bytes": 35_000_000, "need_bytes": 0, "need_files": 0, "global_files": 6,
             "shared": ["兄のスマホ"], "shared_ids": ["PHONE02"], "versioning": "trashcan",
             "remote": {"PHONE02": {"pct": 60.0 if phase < 12 else 100.0,
                                    "need_items": 2 if phase < 12 else 0, "need_bytes": 1_200_000}}},
        ],
        "pending": [
            {"kind": "folder", "folder_id": "camera-demo", "label": "Camera",
             "device_id": "PHONE01", "device_name": "自分のスマホ"},
            {"kind": "device", "device_id": "PHONE03-DEMO", "name": "Pixel 9", "address": "192.168.1.40:22000"},
        ],
        "time": t,
    }


# ───────── 届いたファイルの見張り（v0.3） ─────────

def latest_event_id(client):
    ev = client.get("/rest/events?events=ItemFinished&limit=1&timeout=0") or []
    return ev[-1]["id"] if ev else 0


def wait_items(client, since, timeout=20):
    """since より後に「相手から届いて書き終わった」ファイルを待つ。
    戻り値：(最後のイベント番号, [{folder, item, action, error, type}])"""
    events = client.get(f"/rest/events?events=ItemFinished&since={since}&timeout={timeout}") or []
    last = since
    items = []
    for e in events:
        last = max(last, e.get("id", last))
        d = e.get("data") or {}
        items.append(d)
    return last, items


def long_client(timeout=30):
    """待ち受け用に、時間切れを長くした Client"""
    path = find_config()
    if not path:
        raise SyncthingError("Syncthing の設定ファイルが見つかりません。")
    key, url = read_config(path)
    return Client(key, url, timeout=timeout)


# ───────── v0.5：機器を外す・一時停止・届け具合 ─────────

def remove_device(client, device_id):
    client.request("DELETE", "/rest/config/devices/" + urllib.request.quote(device_id))


def pause_device(client, device_id, pause=True):
    what = "pause" if pause else "resume"
    client.request("POST", f"/rest/system/{what}?device=" + urllib.request.quote(device_id))


def pause_folder(client, folder_id, pause=True):
    client.request("PATCH", "/rest/config/folders/" + urllib.request.quote(folder_id), {"paused": pause})


def completion(client, folder_id, device_id):
    """相手の機器に、このフォルダがどこまで届いているか"""
    c = client.get("/rest/db/completion?folder=" + urllib.request.quote(folder_id)
                   + "&device=" + urllib.request.quote(device_id)) or {}
    return {"pct": c.get("completion", 0.0), "need_items": c.get("needItems", 0),
            "need_bytes": c.get("needBytes", 0)}


def remove_folder(client, folder_id):
    """フォルダの同期をやめる（PC の中のファイルはそのまま残る）"""
    client.request("DELETE", "/rest/config/folders/" + urllib.request.quote(folder_id))


def has_file(client, folder_id, rel, device_id):
    """相手の機器が、このファイルの最新版を持っているか（v0.6）"""
    try:
        info = client.get("/rest/db/file?folder=" + urllib.request.quote(folder_id)
                          + "&file=" + urllib.request.quote(rel)) or {}
    except SyncthingError:
        return False
    return any(a.get("id") == device_id for a in (info.get("availability") or []))
