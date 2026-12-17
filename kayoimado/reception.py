"""かよい窓 v0.4「受付モード」（かんたん登録）

1. 家の Wi-Fi の中だけに、10分間だけ小さな案内ページを開く
2. その住所を QR コードで見せる → スマホで読むと、日本語の手順ページが開く
   （Syncthing-Fork の入手先、このパソコンの ID のコピー、登録のしかた）
3. 受付中に家の中のスマホから届いた「登録の誘い」は、自動で受け入れる
4. 受け入れたら、選んでおいたフォルダの共有の誘いも自動でスマホに出す

Android の決まりで、アプリのインストールと ID の貼り付けだけは本人がする。
"""
import html
import ipaddress
import json
import os
import shutil
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QGroupBox, QCheckBox, QListWidget, QMessageBox,
)

from . import syncthing as st
from .dialogs import qr_pixmap

MINUTES = 10
PORTS = range(8399, 8410)
FORK_URL = "https://f-droid.org/packages/com.github.catfriend1.syncthingfork/"
FDROID_URL = "https://f-droid.org/"


def lan_ip():
    """家の中で使っている、このパソコンの IP アドレス（実際には何も送らない）"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def is_home_address(addr):
    """'192.168.1.5:22000' や '[fe80::1%eno1]:22000' が家の中の住所かどうか"""
    if not addr:
        return False
    a = addr.split("://")[-1]
    if a.startswith("["):
        a = a[1:a.find("]")]
    elif a.count(":") == 1:
        a = a.rsplit(":", 1)[0]
    a = a.split("%")[0]
    try:
        ip = ipaddress.ip_address(a)
    except ValueError:
        return False
    return ip.is_private or ip.is_link_local or ip.is_loopback


PAGE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>かよい窓 かんたん登録</title>
<style>
 body {{ font-family: sans-serif; margin: 0; background: #f6f6f6; color: #222; }}
 header {{ background: #e95420; color: #fff; padding: 16px; font-size: 20px; font-weight: bold; }}
 .step {{ background: #fff; margin: 12px; padding: 14px; border-radius: 12px; box-shadow: 0 1px 3px #0002; }}
 .num {{ display: inline-block; background: #e95420; color: #fff; border-radius: 50%;
         width: 28px; height: 28px; text-align: center; line-height: 28px; margin-right: 6px; }}
 a.btn, button {{ display: block; width: 100%; box-sizing: border-box; margin-top: 10px; padding: 14px;
         font-size: 17px; border: none; border-radius: 10px; background: #e95420; color: #fff;
         text-align: center; text-decoration: none; }}
 a.sub {{ background: #777; }}
 .id {{ font-family: monospace; font-size: 15px; word-break: break-all; background: #f0f0f0;
        padding: 10px; border-radius: 8px; margin-top: 8px; }}
 ol {{ padding-left: 22px; line-height: 1.7; }}
 #st {{ font-size: 17px; font-weight: bold; }}
 .ok {{ color: #1e8e3e; }}
</style></head><body>
<header>かよい窓 かんたん登録</header>
<div class="step"><span class="num">1</span><b>Syncthing-Fork を入れる</b>
 <p>もう入っていれば、2 へ進んでください。</p>
 <a class="btn" href="{fork}">Syncthing-Fork の入手ページを開く</a>
 <a class="btn sub" href="{fdroid}">（F-Droid が無いとき）F-Droid を入れる</a>
</div>
<div class="step"><span class="num">2</span><b>パソコンの ID をコピーする</b>
 <div class="id" id="pcid">{device_id}</div>
 <button onclick="cp()">ID をコピーする</button>
 <div id="cpmsg"></div>
</div>
<div class="step"><span class="num">3</span><b>Syncthing-Fork にパソコンを登録する</b>
 <ol>
  <li>Syncthing-Fork を開き、「デバイス」の画面にする</li>
  <li>「＋」（デバイスを追加）を押す</li>
  <li>デバイス ID の欄を長押しして「貼り付け」</li>
  <li>名前は「{pc_name}」など、わかりやすく</li>
  <li>右上の保存（✓）を押す</li>
 </ol>
</div>
<div class="step"><span class="num">4</span><b>パソコンが受け入れるのを待つ</b>
 <p id="st">パソコンが受け入れるのを待っています…</p>
</div>
<div class="step"><span class="num">5</span><b>フォルダの共有を受け入れる</b>
 <p>しばらくすると、スマホに「フォルダを共有しますか」というお知らせが届きます
 （届かないときは、Syncthing-Fork を開いて「フォルダ」の画面を見てください）。</p>
 <ol>
  <li>お知らせ（または「フォルダ」の画面の表示）を押して「追加」</li>
  <li><b>保存先（ディレクトリ）</b>を選ぶ。選ぶ画面が出ないときは、下の［住所をコピー］で写して、ディレクトリの欄に貼り付け</li>
  <li>右上の保存（✓）を押す</li>
 </ol>
 <div id="myfolders" class="small">パソコンが受け入れると、このスマホに届くフォルダと、おすすめの保存先がここに出ます。</div>
 <p>これで完了です。パソコンでそのフォルダに入れたファイルが、自動でスマホに届きます。</p>
 <p style="color:#666">通信量が気になるときは、Syncthing-Fork の設定の「動作条件」で「Wi-Fi のときだけ」を選んでおくと安心です。</p>
</div>
<div class="step"><span class="num">6</span><b>（必要なら）スマホのフォルダをパソコンに送る</b>
 <p class="small">カメラの写真などをパソコンに集めたいときは、Syncthing-Fork の「フォルダ」の画面で「＋」を押し、
 ディレクトリに下の住所を貼り付けて、共有する相手にパソコンを選んで保存します。
 パソコンのかよい窓に「フォルダの共有の誘い」が届くので、パソコンで受け入れてください。</p>
 @@COMMON@@
</div>
@@APK@@
<script>
function cp() {{ copyText(document.getElementById('pcid').innerText, 'cpmsg'); }}
{copy_js}
function poll() {{
  fetch('/status').then(r => r.json()).then(j => {{
    var s = document.getElementById('st');
    if (j.accepted.length) {{ s.className = 'ok'; s.innerText = '✔ パソコンが「' + j.accepted.join('、') + '」を受け入れました！ 5 へ進んでください'; }}
    if (j.folders && j.folders.length) showFolders(j.folders);
    if (!j.open) {{ s.innerText += '（受付は終わりました）'; return; }}
    setTimeout(poll, 3000);
  }}).catch(() => setTimeout(poll, 5000));
}}
var shown = '';
function esc(t) {{ var d = document.createElement('div'); d.innerText = t; return d.innerHTML; }}
function copyMf(i) {{ copyText(document.getElementById('mf' + i).innerText, 'mfm' + i); }}
function showFolders(fs) {{
  var key = JSON.stringify(fs);
  if (key === shown) return;
  shown = key;
  var h = '<div class="small"><b>このスマホに届くフォルダ</b>（同じ名前のものを受け入れてください）</div>';
  fs.forEach(function(f, i) {{
    h += '<div class="fcard"><div class="fname">📁 ' + esc(f.label) + '</div>'
      + '<div class="small">スマホでの保存先（おすすめ）：</div>'
      + '<div class="id" id="mf' + i + '">' + esc(f.path) + '</div>'
      + '<button onclick="copyMf(' + i + ')">住所をコピー</button>'
      + '<div class="msg" id="mfm' + i + '"></div>'
      + (f.kind ? '<div class="small">フォルダの種類は「<b>' + esc(f.kind) + '</b>」を選ぶと、パソコンと向きがそろいます。</div>' : '')
      + '</div>';
  }});
  var box = document.getElementById('myfolders');
  box.className = '';
  box.innerHTML = h;
}}
poll();
</script>
</body></html>
"""


COPY_JS = """
function copyText(t, msgId) {
  var done = function() { var m = document.getElementById(msgId); if (m) m.innerText = '✔ コピーしました。Syncthing-Fork の欄を長押しして「貼り付け」'; };
  var old = function() {
    var a = document.createElement('textarea'); a.value = t; a.setAttribute('readonly', '');
    a.style.position = 'fixed'; a.style.top = '0'; a.style.opacity = '0';
    document.body.appendChild(a); a.select(); a.setSelectionRange(0, t.length);
    var ok = false; try { ok = document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(a);
    if (ok) { done(); } else { var m = document.getElementById(msgId); if (m) m.innerText = 'コピーできませんでした。住所を長押しして選んでコピーしてください'; }
  };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(t).then(done, old);
  } else {
    old();
  }
}
"""

PHONE_ROOT = "/storage/emulated/0"
PHONE_TYPE = {   # PC 側の向き → スマホ側でのおすすめの種類
    "sendonly": "受信のみ（Receive Only）",
    "receiveonly": "送信のみ（Send Only）",
    "sendreceive": "送受信（Send & Receive）",
}


def phone_path(label):
    safe = "".join("_" if c in '/\\:*?"<>|' else c for c in label).strip() or "フォルダ"
    return f"{PHONE_ROOT}/{safe}"


def folders_html(folders):
    """フォルダごとの「おすすめの保存先」と［住所をコピー］ボタン"""
    if not folders:
        return ""
    cards = []
    for i, f in enumerate(folders):
        path = phone_path(f["label"])
        kind = PHONE_TYPE.get(f.get("type", "sendreceive"), "")
        cards.append(
            f'<div class="fcard"><div class="fname">📁 {html.escape(f["label"])}</div>'
            f'<div class="small">スマホでの保存先（おすすめ）：</div>'
            f'<div class="id" id="p{i}">{html.escape(path)}</div>'
            f'<button onclick="copyText(document.getElementById(\'p{i}\').innerText, \'m{i}\')">住所をコピー</button>'
            f'<div class="msg" id="m{i}"></div>'
            + (f'<div class="small">フォルダの種類は「<b>{html.escape(kind)}</b>」を選ぶと、パソコンと向きがそろいます。</div>' if kind else "")
            + '</div>')
    return '<div class="flist">' + "".join(cards) + "</div>"


# スマホの主なフォルダ（スマホから PC へ送るときに使う）
PHONE_COMMON = [
    ("📷", "カメラで撮った写真", "DCIM/Camera", "写真を PC に集めたいとき"),
    ("⬇", "ダウンロードしたファイル", "Download", "ブラウザやメールで保存したもの"),
    ("📱", "スクリーンショット", "Pictures/Screenshots", "画面の写真"),
    ("🖼", "写真全般（アプリが保存したもの）", "Pictures", "LINE などのアプリが保存した画像も入ることがあります"),
    ("📄", "書類", "Documents", "PDF やメモ"),
    ("🎵", "音楽", "Music", "スマホの音楽"),
]


def common_html():
    cards = []
    for i, (icon, name, rel, note) in enumerate(PHONE_COMMON):
        path = f"{PHONE_ROOT}/{rel}"
        cards.append(
            f'<div class="fcard"><div class="fname">{icon} {html.escape(name)}</div>'
            f'<div class="small">{html.escape(note)}</div>'
            f'<div class="id" id="c{i}">{html.escape(path)}</div>'
            f'<button onclick="copyText(document.getElementById(\'c{i}\').innerText, \'cm{i}\')">住所をコピー</button>'
            f'<div class="msg" id="cm{i}"></div></div>')
    return "".join(cards)


FOLDER_CSS = """
 .fcard { border: 1px solid #ddd; border-radius: 10px; padding: 10px; margin: 10px 0; background: #fffaf7; }
 .fname { font-weight: bold; font-size: 17px; }
 .small { font-size: 14px; color: #555; margin-top: 6px; }
 .msg { color: #1e8e3e; font-size: 14px; margin-top: 4px; }
"""


def build_page(template, folders, **values):
    """テンプレートに値を入れ、CSS・コピー用の JS・フォルダ一覧を差し込む"""
    page = template.format(copy_js="@@COPYJS@@", folders_html="@@FOLDERS@@", css="@@CSS@@", **values)
    page = page.replace("@@COPYJS@@", COPY_JS).replace("@@FOLDERS@@", folders_html(list(folders)))
    page = page.replace("@@COMMON@@", common_html())
    if "@@CSS@@" in page:
        return page.replace("@@CSS@@", FOLDER_CSS)
    return page.replace("</style>", FOLDER_CSS + "</style>", 1)

FOLDER_PAGE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>かよい窓 スマホの保存先</title>
<style>
 body {{ font-family: sans-serif; margin: 0; background: #f6f6f6; color: #222; }}
 header {{ background: #e95420; color: #fff; padding: 16px; font-size: 20px; font-weight: bold; }}
 .step {{ background: #fff; margin: 12px; padding: 14px; border-radius: 12px; box-shadow: 0 1px 3px #0002; }}
 button {{ display: block; width: 100%; box-sizing: border-box; margin-top: 8px; padding: 12px;
         font-size: 17px; border: none; border-radius: 10px; background: #e95420; color: #fff; }}
 .id {{ font-family: monospace; font-size: 15px; word-break: break-all; background: #f0f0f0;
        padding: 10px; border-radius: 8px; margin-top: 6px; }}
 ol {{ padding-left: 22px; line-height: 1.7; }}
{css}
</style></head><body>
<header>かよい窓 スマホの保存先</header>
<div class="step">
 <b>使い方</b>
 <ol>
  <li>Syncthing-Fork で、フォルダの共有のお知らせ（または「フォルダ」の画面）を開いて「追加」</li>
  <li>下の一覧から同じ名前のフォルダを探して［住所をコピー］</li>
  <li>Syncthing-Fork の<b>ディレクトリ</b>の欄を長押しして「貼り付け」</li>
  <li>右上の保存（✓）を押す</li>
 </ol>
 <p class="small">フォルダがまだ無くても、Syncthing-Fork が自動で作ります。「書き込めません」と出たときは、
 Android の設定で Syncthing-Fork に「すべてのファイルへのアクセス」を許可してください。</p>
</div>
<div class="step"><b>📥 パソコンから届くフォルダの保存先</b>{folders_html}</div>
<div class="step"><b>📤 スマホのフォルダをパソコンに送るとき</b>
 <p class="small">Syncthing-Fork の「フォルダ」の画面で「＋」を押し、ディレクトリにこの住所を貼り付けます。
 共有する相手にパソコンを選んで保存すると、かよい窓に「フォルダの共有の誘い」が届きます。
 機種によって場所が少し違うことがあります。</p>
 @@COMMON@@
</div>
<script>{copy_js}</script>
</body></html>
"""


APK_NAME = "kayoimado-phone.apk"


def find_phone_apk(settings_path=None):
    """配れるかよい窓スマホ版の APK を探す（いちばん新しいもの）"""
    import glob
    found = []
    # 自分で選んだ APK も候補に入れて、いちばん新しいものを使う
    # （前に 0.8.0 を選んでいても、0.9.0 を作ればそちらに切りかわる）
    if settings_path and os.path.isfile(os.path.expanduser(settings_path)):
        found.append(os.path.expanduser(settings_path))
    pats = [
        "~/development/KayoiMado/phone/dist/kayoimado-phone_*.apk",
        "~/.local/share/kayoimado/kayoimado-phone*.apk",
        "/usr/share/kayoimado/kayoimado-phone*.apk",
        "~/ダウンロード/kayoimado-phone*.apk",
        "~/Downloads/kayoimado-phone*.apk",
    ]
    for p in pats:
        found += glob.glob(os.path.expanduser(p))
    return max(found, key=os.path.getmtime) if found else None


def apk_html(apk):
    if not apk:
        return ""
    mb = os.path.getsize(apk) / 1024 / 1024
    return f"""<div class="step"><span class="num">7</span><b>（おすすめ）かよい窓スマホ版を入れる</b>
 <p class="small">Syncthing-Fork の前に立つ日本語のアプリです。次からフォルダの誘いが届いたら、
 ［受け入れる］を押すだけで保存先も向きも自動で決まります。</p>
 <a class="btn" href="/{APK_NAME}" download>📥 かよい窓スマホ版をダウンロード（約 {mb:.0f} MB）</a>
 <p class="small">ダウンロードが終わったら通知を押して入れます。「この提供元のアプリを許可」と聞かれたら、
 許可してから［インストール］を押してください。<br>
 はじめて開いたときに Syncthing-Fork の「API キー」を聞かれます。調べ方はアプリの画面に書いてあります。</p>
</div>"""


class ReceptionServer:
    """案内ページを出す小さなウェブサーバー（家の中だけ・時間限定）"""

    def __init__(self, device_id, pc_name, folders=(), page=None, apk=None):
        self.state = {"accepted": [], "open": True, "folders": []}
        if page is None:
            page = build_page(PAGE, folders, fork=FORK_URL, fdroid=FDROID_URL,
                              device_id=html.escape(device_id), pc_name=html.escape(pc_name))
        page = localize(page.replace("@@APK@@", apk_html(apk))).encode("utf-8")
        state = self.state

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/status":
                    body = json.dumps(state, ensure_ascii=False).encode("utf-8")
                    ctype = "application/json; charset=utf-8"
                elif self.path in ("/", "/index.html"):
                    body, ctype = page, "text/html; charset=utf-8"
                elif self.path == "/" + APK_NAME and apk and os.path.isfile(apk):
                    # スマホ版の APK をそのまま渡す（大きいので少しずつ送る）
                    self.send_response(200)
                    self.send_header("Content-Type", "application/vnd.android.package-archive")
                    self.send_header("Content-Disposition", f'attachment; filename="{APK_NAME}"')
                    self.send_header("Content-Length", str(os.path.getsize(apk)))
                    self.end_headers()
                    try:
                        with open(apk, "rb") as f:
                            shutil.copyfileobj(f, self.wfile, 1024 * 256)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.ip = lan_ip()
        self.httpd = None
        for port in PORTS:
            try:
                self.httpd = ThreadingHTTPServer((self.ip, port), Handler)
                break
            except OSError:
                continue
        if self.httpd is None:
            raise OSError("案内ページを開けませんでした（使えるポートがありません）")
        self.port = self.httpd.server_address[1]
        self.url = f"http://{self.ip}:{self.port}/"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.state["open"] = False
        # 最後の「受付は終わりました」をページに伝えてから閉じる
        httpd = self.httpd

        def later():
            time.sleep(4)
            httpd.shutdown()
            httpd.server_close()
        threading.Thread(target=later, daemon=True).start()


class ReceptionDialog(QDialog):
    def __init__(self, window, snap, demo=False):
        super().__init__(window)
        self.win = window
        self.demo = demo
        self.accepted = []
        self.setWindowTitle("🪄 受付モード（かんたん登録）")
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)

        intro = QLabel("スマホを<b>このパソコンと同じ Wi-Fi</b> につないで、カメラでこの QR コードを読み取ってください。"
                       "<br>スマホに手順のページが開きます。受付中に届いた登録は、かよい窓が自動で受け入れます。")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        row = QHBoxLayout()
        row.addWidget(QLabel("登録する機器の名前："))
        self.name = QLineEdit(self.default_name(snap))
        row.addWidget(self.name, 1)
        lay.addLayout(row)

        fbox = QGroupBox("受け入れたら、このフォルダをスマホと共有する")
        fl = QVBoxLayout(fbox)
        self.folder_boxes = {}
        for f in snap["folders"]:
            cb = QCheckBox(f"「{f['label']}」")
            cb.setChecked("おくりもの" in f["label"])
            self.folder_boxes[f["id"]] = (cb, f)
            fl.addWidget(cb)
        if not snap["folders"]:
            fl.addWidget(QLabel("（まだフォルダがありません。あとで「＋ フォルダを作る」で共有できます）"))
        lay.addWidget(fbox)

        st_ = getattr(window, "settings", None)
        self.apk = find_phone_apk(st_.data.get("phone_apk") if st_ else None)
        arow = QHBoxLayout()
        self.apk_label = QLabel()
        self.apk_label.setWordWrap(True)
        arow.addWidget(self.apk_label, 1)
        pick = QPushButton("📂 APK を選ぶ")
        pick.setToolTip("ページから配る、かよい窓スマホ版の APK を選びます（次の受付から使います）")
        pick.clicked.connect(self.pick_apk)
        arow.addWidget(pick)
        lay.addLayout(arow)
        self.show_apk()

        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.pic)
        self.url_label = QLabel()
        self.url_label.setAlignment(Qt.AlignCenter)
        self.url_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.url_label)
        self.timer_label = QLabel()
        self.timer_label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.timer_label)

        lay.addWidget(QLabel("受け入れた機器："))
        self.list = QListWidget()
        self.list.setMaximumHeight(80)
        lay.addWidget(self.list)
        tip = QLabel("ページが開かないときは：スマホが同じ Wi-Fi か確かめてください。"
                     "ファイアウォール（ufw）を使っている場合は、ポートを開ける必要があります。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #5f6368;")
        lay.addWidget(tip)
        close = QPushButton("受付を終わる")
        close.clicked.connect(self.close)
        lay.addWidget(close)

        self.server = None
        if not demo:
            try:
                self.server = ReceptionServer(snap["my_id"], "自宅のパソコン", snap["folders"], apk=self.apk)
                url = self.server.url
            except OSError as e:
                QMessageBox.warning(self, "かよい窓", str(e))
                url = ""
        else:
            url = "http://192.168.1.10:8399/"
        if url:
            pm = qr_pixmap(url, scale=7)
            if pm:
                self.pic.setPixmap(pm)
            else:
                self.pic.setText("QR コードを出すには python3-qrcode を入れてください")
            self.url_label.setText(f"スマホのブラウザで開く住所：{url}")

        self.deadline = time.time() + MINUTES * 60
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.update_timer)
        self.tick.start(1000)
        self.update_timer()

    def show_apk(self):
        if self.apk:
            self.apk_label.setText(f"📱 スマホ版：ページからダウンロードできます（{os.path.basename(self.apk)}）")
        else:
            self.apk_label.setText("📱 スマホ版の APK が見つかりません（なくても登録はできます）")

    def pick_apk(self):
        from PySide6.QtWidgets import QFileDialog
        # 今の APK のフォルダ（なければ phone/dist）から開く
        start = os.path.dirname(self.apk) if self.apk else os.path.expanduser("~/development/KayoiMado/phone/dist")
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "かよい窓スマホ版の APK", self.apk or start, "APK (*.apk)")
        if not path:
            return
        st_ = getattr(self.win, "settings", None)
        if st_:
            st_.data["phone_apk"] = path
            st_.save()
        self.apk = path
        self.show_apk()
        QMessageBox.information(self, "かよい窓", "次に受付モードを開いたときから、ページで配ります。")

    @staticmethod
    def default_name(snap):
        from .i18n import T
        names = {d["name"] for d in snap["devices"]}
        for cand in ("自分のスマホ", "兄のスマホ", "母のスマホ"):
            if T(cand) not in names:
                return T(cand)
        return T("新しいスマホ")

    def update_timer(self):
        left = int(self.deadline - time.time())
        if left <= 0:
            self.timer_label.setText("受付は終わりました")
            self.close()
            return
        self.timer_label.setText(f"⏳ 受付中：あと {left // 60}分{left % 60:02d}秒")

    def handle_snapshot(self, snap):
        """届いた登録の誘いのうち、家の中からのものを自動で受け入れる"""
        if self.demo:
            return
        for p in snap.get("pending", []):
            if p["kind"] != "device" or p["device_id"] in [a[0] for a in self.accepted]:
                continue
            if not is_home_address(p.get("address", "")):
                continue
            name = self.name.text().strip() or p["name"]
            if any(a[1] == name for a in self.accepted):
                name = f"{name}（{p['name']}）"
            try:
                c = st.connect()
                st.accept_device(c, p["device_id"], name)
                current = {f["id"]: f for f in snap["folders"]}
                for fid, (cb, f) in self.folder_boxes.items():
                    if cb.isChecked() and fid in current:
                        ids = list(dict.fromkeys(current[fid]["shared_ids"] + [p["device_id"]]))
                        st.update_folder(c, fid, device_ids=ids)
            except st.SyncthingError as e:
                self.win.statusBar().showMessage(f"自動の受け入れに失敗しました：{e}", 8000)
                continue
            self.accepted.append((p["device_id"], name))
            if self.server:
                self.server.state["accepted"].append(name)
                # このスマホに共有したフォルダの保存先を、スマホのページに続けて出す
                have = {x["label"] for x in self.server.state["folders"]}
                for fid, (cb, f) in self.folder_boxes.items():
                    if cb.isChecked() and f["label"] not in have:
                        self.server.state["folders"].append({
                            "label": f["label"], "path": phone_path(f["label"]),
                            "kind": localize(PHONE_TYPE.get(f.get("type", "sendreceive"), ""))})
            self.list.addItem(f"✔ {name}（{p.get('address', '')}）")
            self.win.statusBar().showMessage(f"🪄 「{name}」を自動で受け入れました", 8000)
            self.win.pending_key = None
            # 次の人のために、名前の候補を変えておく
            self.name.setText(self.default_name({"devices": snap["devices"] + [{"name": name}]}))

    def closeEvent(self, e):
        self.tick.stop()
        if self.server:
            self.server.stop()
            self.server = None
        self.win.reception = None
        super().closeEvent(e)


class FolderGuideDialog(QDialog):
    """スマホの保存先（フォルダの住所）をコピーできるページを、QR コードで見せる"""

    def __init__(self, window, snap, demo=False):
        super().__init__(window)
        self.setWindowTitle("📱 スマホの保存先")
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        folders = [f for f in snap["folders"] if f["shared_ids"]] or snap["folders"]
        intro = QLabel("スマホで Syncthing-Fork のフォルダの保存先（ディレクトリ）を決めるときに使います。"
                       "<br>スマホを<b>同じ Wi-Fi</b> につないで、カメラでこの QR コードを読み取ってください。"
                       "<br>フォルダごとに［住所をコピー］ボタンが並んだページが開きます。")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        names = QLabel("載せるフォルダ：" + "、".join(f"「{f['label']}」" for f in folders))
        names.setWordWrap(True)
        names.setStyleSheet("color: #5f6368;")
        lay.addWidget(names)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.pic)
        self.url_label = QLabel()
        self.url_label.setAlignment(Qt.AlignCenter)
        self.url_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.url_label)
        self.timer_label = QLabel()
        self.timer_label.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.timer_label)
        close = QPushButton("閉じる")
        close.clicked.connect(self.close)
        lay.addWidget(close)

        self.server = None
        url = "http://192.168.1.10:8399/"
        if not demo:
            try:
                self.server = ReceptionServer(snap["my_id"], "", page=build_page(FOLDER_PAGE, folders))
                url = self.server.url
            except OSError as e:
                QMessageBox.warning(self, "かよい窓", str(e))
                url = ""
        if url:
            pm = qr_pixmap(url, scale=7)
            if pm:
                self.pic.setPixmap(pm)
            self.url_label.setText(f"スマホのブラウザで開く住所：{url}")
        self.deadline = time.time() + MINUTES * 60
        self.tick = QTimer(self)
        self.tick.timeout.connect(self.update_timer)
        self.tick.start(1000)
        self.update_timer()

    def update_timer(self):
        left = int(self.deadline - time.time())
        if left <= 0:
            self.close()
            return
        self.timer_label.setText(f"⏳ ページを開いている時間：あと {left // 60}分{left % 60:02d}秒")

    def closeEvent(self, e):
        self.tick.stop()
        if self.server:
            self.server.stop()
            self.server = None
        super().closeEvent(e)


# ---- スマホに出すページの英語版（v0.9） ----
# ページの日本語を、この表で英語に置きかえる（長いものから順に）。
PAGE_EN = [
    ('<html lang="ja">', '<html lang="en">'),
    ("かよい窓 かんたん登録", "KayoiMado easy setup"),
    ("かよい窓 スマホの保存先", "KayoiMado phone folders"),
    ("Syncthing-Fork を入れる", "Install Syncthing-Fork"),
    ("もう入っていれば、2 へ進んでください。", "If it is already installed, go to step 2."),
    ("Syncthing-Fork の入手ページを開く", "Open the Syncthing-Fork download page"),
    ("（F-Droid が無いとき）F-Droid を入れる", "(No F-Droid yet?) Get F-Droid"),
    ("パソコンの ID をコピーする", "Copy the PC's ID"),
    ("ID をコピーする", "Copy ID"),
    ("Syncthing-Fork にパソコンを登録する", "Add the PC in Syncthing-Fork"),
    ("Syncthing-Fork を開き、「デバイス」の画面にする", "Open Syncthing-Fork and go to “Devices”"),
    ("「＋」（デバイスを追加）を押す", "Tap “+” (add device)"),
    ("デバイス ID の欄を長押しして「貼り付け」", "Long-press the Device ID field and paste"),
    ("」など、わかりやすく", "” or any name you like"),
    ("名前は「", "Name it “"),
    ("右上の保存（✓）を押す", "Tap save (✓) at the top right"),
    ("パソコンが受け入れるのを待っています…", "Waiting for the PC to accept…"),
    ("パソコンが受け入れるのを待つ", "Wait for the PC to accept"),
    ("フォルダの共有を受け入れる", "Accept the shared folders"),
    ("しばらくすると、スマホに「フォルダを共有しますか」というお知らせが届きます\n （届かないときは、Syncthing-Fork を開いて「フォルダ」の画面を見てください）。",
     "Soon the phone gets a “share folder?” notification\n (if not, open Syncthing-Fork and look at “Folders”)."),
    ("お知らせ（または「フォルダ」の画面の表示）を押して「追加」", "Tap the notification (or the entry under “Folders”) and choose “Add”"),
    ("<b>保存先（ディレクトリ）</b>を選ぶ。選ぶ画面が出ないときは、下の［住所をコピー］で写して、ディレクトリの欄に貼り付け",
     "Choose the <b>directory</b>. If there is no picker, use [Copy path] below and paste it into the directory field"),
    ("パソコンが受け入れると、このスマホに届くフォルダと、おすすめの保存先がここに出ます。",
     "Once the PC accepts, the folders for this phone and suggested paths appear here."),
    ("これで完了です。パソコンでそのフォルダに入れたファイルが、自動でスマホに届きます。",
     "That's it. Files put in that folder on the PC arrive on this phone automatically."),
    ("通信量が気になるときは、Syncthing-Fork の設定の「動作条件」で「Wi-Fi のときだけ」を選んでおくと安心です。",
     "To save mobile data, choose “Wi-Fi only” under Run conditions in Syncthing-Fork's settings."),
    ("（必要なら）スマホのフォルダをパソコンに送る", "(Optional) Send a phone folder to the PC"),
    ("カメラの写真などをパソコンに集めたいときは、Syncthing-Fork の「フォルダ」の画面で「＋」を押し、\n ディレクトリに下の住所を貼り付けて、共有する相手にパソコンを選んで保存します。\n パソコンのかよい窓に「フォルダの共有の誘い」が届くので、パソコンで受け入れてください。",
     "To collect camera photos etc. on the PC, tap “+” under “Folders” in Syncthing-Fork,\n paste a path below into the directory field, share it with the PC and save.\n KayoiMado on the PC then shows an invitation; accept it there."),
    ("（おすすめ）かよい窓スマホ版を入れる", "(Recommended) Install KayoiMado for Android"),
    ("Syncthing-Fork の前に立つ日本語のアプリです。次からフォルダの誘いが届いたら、\n ［受け入れる］を押すだけで保存先も向きも自動で決まります。",
     "A small app in front of Syncthing-Fork (Japanese UI). Next time a folder invitation arrives,\n just tap [Accept] and the path and direction are filled in."),
    ("かよい窓スマホ版をダウンロード（約", "Download KayoiMado for Android (about"),
    (" MB）</a>", " MB)</a>"),
    ("ダウンロードが終わったら通知を押して入れます。「この提供元のアプリを許可」と聞かれたら、\n 許可してから［インストール］を押してください。",
     "When the download finishes, tap the notification to install. If asked to allow apps from this source,\n allow it and then tap [Install]."),
    ("はじめて開いたときに Syncthing-Fork の「API キー」を聞かれます。調べ方はアプリの画面に書いてあります。",
     "On first start it asks for Syncthing-Fork's API key; the app explains where to find it."),
    ("Syncthing-Fork で、フォルダの共有のお知らせ（または「フォルダ」の画面）を開いて「追加」",
     "In Syncthing-Fork, open the share notification (or “Folders”) and choose “Add”"),
    ("下の一覧から同じ名前のフォルダを探して［住所をコピー］", "Find the folder with the same name below and tap [Copy path]"),
    ("Syncthing-Fork の<b>ディレクトリ</b>の欄を長押しして「貼り付け」", "Long-press the <b>directory</b> field in Syncthing-Fork and paste"),
    ("フォルダがまだ無くても、Syncthing-Fork が自動で作ります。「書き込めません」と出たときは、\n Android の設定で Syncthing-Fork に「すべてのファイルへのアクセス」を許可してください。",
     "Syncthing-Fork creates the folder if it does not exist. If it says it cannot write,\n allow “All files access” for Syncthing-Fork in Android settings."),
    ("📥 パソコンから届くフォルダの保存先", "📥 Paths for folders from the PC"),
    ("📤 スマホのフォルダをパソコンに送るとき", "📤 Sending a phone folder to the PC"),
    ("Syncthing-Fork の「フォルダ」の画面で「＋」を押し、ディレクトリにこの住所を貼り付けます。\n 共有する相手にパソコンを選んで保存すると、かよい窓に「フォルダの共有の誘い」が届きます。\n 機種によって場所が少し違うことがあります。",
     "Tap “+” under “Folders” in Syncthing-Fork and paste one of these paths as the directory.\n Share it with the PC and save; KayoiMado then shows an invitation.\n Paths can differ slightly between phones."),
    ("使い方", "How to use"),
    ("このスマホに届くフォルダ", "Folders for this phone"),
    ("（同じ名前のものを受け入れてください）", " (accept the ones with the same name)"),
    ("スマホでの保存先（おすすめ）：", "Suggested path on the phone:"),
    ("住所をコピー", "Copy path"),
    ("フォルダの種類は「<b>", "Choose folder type “<b>"),
    ("</b>」を選ぶと、パソコンと向きがそろいます。", "</b>” to match the PC."),
    ("✔ パソコンが「", "✔ The PC accepted “"),
    ("」を受け入れました！ 5 へ進んでください", "”! Go on to step 5"),
    ("（受付は終わりました）", " (reception has ended)"),
    ("✔ コピーしました。Syncthing-Fork の欄を長押しして「貼り付け」", "✔ Copied. Long-press the field in Syncthing-Fork and paste"),
    ("コピーできませんでした。住所を長押しして選んでコピーしてください", "Could not copy. Long-press the path to select and copy it"),
    ("受信のみ（Receive Only）", "Receive Only"), ("送信のみ（Send Only）", "Send Only"),
    ("送受信（Send & Receive）", "Send & Receive"),
    ("カメラで撮った写真", "Camera photos"), ("写真を PC に集めたいとき", "To collect photos on the PC"),
    ("ダウンロードしたファイル", "Downloads"), ("ブラウザやメールで保存したもの", "Saved from the browser or mail"),
    ("スクリーンショット", "Screenshots"), ("画面の写真", "Pictures of the screen"),
    ("写真全般（アプリが保存したもの）", "Pictures (saved by apps)"),
    ("LINE などのアプリが保存した画像も入ることがあります", "Images saved by apps such as LINE may be here too"),
    ("書類", "Documents"), ("PDF やメモ", "PDFs and notes"), ("音楽", "Music"), ("スマホの音楽", "Music on the phone"),
    ("、", ", "),
]
PAGE_EN.sort(key=lambda kv: -len(kv[0]))


def localize(page):
    """英語モードなら、スマホに出すページを英語にする"""
    from . import i18n
    if i18n.LANG != "en":
        return page
    for ja, en in PAGE_EN:
        page = page.replace(ja, en)
    return page
