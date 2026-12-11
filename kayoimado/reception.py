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
  <li><b>保存先（ディレクトリ）</b>を選ぶ。わかりやすいように<br>「内部ストレージ」の中に、フォルダと同じ名前で作るのがおすすめ<br>
      （例：<b>司法書士クエスト</b>、<b>兄とのおくりもの</b>）</li>
  <li>右上の保存（✓）を押す</li>
 </ol>
 <p>これで完了です。パソコンでそのフォルダに入れたファイルが、自動でスマホに届きます。</p>
 <p style="color:#666">通信量が気になるときは、Syncthing-Fork の設定の「動作条件」で「Wi-Fi のときだけ」を選んでおくと安心です。</p>
</div>
<script>
function cp() {{
  var t = document.getElementById('pcid').innerText;
  var done = function() {{ document.getElementById('cpmsg').innerText = 'コピーしました'; }};
  if (navigator.clipboard && window.isSecureContext) {{
    navigator.clipboard.writeText(t).then(done);
  }} else {{
    var a = document.createElement('textarea'); a.value = t; document.body.appendChild(a);
    a.select(); try {{ document.execCommand('copy'); done(); }} catch (e) {{}}
    document.body.removeChild(a);
  }}
}}
function poll() {{
  fetch('/status').then(r => r.json()).then(j => {{
    var s = document.getElementById('st');
    if (j.accepted.length) {{ s.className = 'ok'; s.innerText = '✔ パソコンが「' + j.accepted.join('、') + '」を受け入れました！'; }}
    if (!j.open) {{ s.innerText += '（受付は終わりました）'; return; }}
    setTimeout(poll, 3000);
  }}).catch(() => setTimeout(poll, 5000));
}}
poll();
</script>
</body></html>
"""


class ReceptionServer:
    """案内ページを出す小さなウェブサーバー（家の中だけ・時間限定）"""

    def __init__(self, device_id, pc_name):
        self.state = {"accepted": [], "open": True}
        page = PAGE.format(fork=FORK_URL, fdroid=FDROID_URL,
                           device_id=html.escape(device_id), pc_name=html.escape(pc_name)).encode("utf-8")
        state = self.state

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/status":
                    body = json.dumps(state, ensure_ascii=False).encode("utf-8")
                    ctype = "application/json; charset=utf-8"
                elif self.path in ("/", "/index.html"):
                    body, ctype = page, "text/html; charset=utf-8"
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
                self.server = ReceptionServer(snap["my_id"], "自宅のパソコン")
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

    @staticmethod
    def default_name(snap):
        names = {d["name"] for d in snap["devices"]}
        for cand in ("自分のスマホ", "兄のスマホ", "母のスマホ"):
            if cand not in names:
                return cand
        return "新しいスマホ"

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
