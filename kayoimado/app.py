"""かよい窓の画面

Syncthing の様子（動いているか・機器がつながっているか・フォルダの同期の進み具合）を
日本語で見せる。v0.2 からは、届いた誘いの受け入れや、フォルダの作成・設定もできる。
"""
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

from PySide6.QtCore import Qt, QThread, QTimer, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QColor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QGroupBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QLineEdit, QMessageBox, QAbstractItemView, QInputDialog, QTabWidget,
)

from . import __version__
from . import syncthing as st
from . import dialogs
from .exchange import ExchangeTab
from .reception import ReceptionDialog

REFRESH_MS = 3000

DEV_EMPTY = "まだ機器が登録されていません。上の「📱 QR コードでスマホを登録」から始めましょう。"
FOLDER_EMPTY = "まだ同期するフォルダがありません。下の「＋ フォルダを作る」か、スマホから誘ってください。"

DIRECTION = {
    "sendreceive": "⇄ 両方向",
    "sendonly": "→ このPCから送るだけ",
    "receiveonly": "← このPCは受け取るだけ",
    "receiveencrypted": "🔒 暗号化して預かる",
}

STATE = {
    "idle": "✔ 同期済み",
    "scanning": "🔍 中身を調べています",
    "scan-waiting": "⏳ 調べる順番待ち",
    "syncing": "🔄 同期中",
    "sync-preparing": "🔄 同期の準備中",
    "sync-waiting": "⏳ 同期の順番待ち",
    "cleaning": "🧹 片付け中",
    "clean-waiting": "⏳ 片付けの順番待ち",
    "error": "⚠ エラー",
    "stopped": "⚠ 止まっています",
    "unknown": "？ わかりません",
}

VERSIONING = {
    "": "なし",
    "trashcan": "🗑 ゴミ箱あり",
    "simple": "🗂 古い版を保存",
    "staggered": "🗂 段階的に保存",
    "external": "🗂 外部の仕組み",
}

GREEN = QColor("#1e8e3e")
RED = QColor("#c5221f")
GRAY = QColor("#5f6368")
ORANGE = QColor("#e37400")


def human_bytes(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def ago(iso):
    """'2026-12-11T00:12:00+09:00' のような時刻を「3分前」に"""
    if not iso:
        return "—"
    try:
        s = iso.replace("Z", "+00:00")
        if "." in s:  # 秒の小数点以下を切る（Python の fromisoformat 対策）
            head, rest = s.split(".", 1)
            tz = ""
            for sep in ("+", "-"):
                if sep in rest:
                    tz = sep + rest.split(sep, 1)[1]
                    break
            s = head + tz
        t = datetime.fromisoformat(s)
        if t.tzinfo is None:
            t = t.astimezone()
        if t.year < 2000:
            return "まだ一度もつながっていません"
        sec = (datetime.now(timezone.utc) - t).total_seconds()
    except ValueError:
        return iso
    if sec < 60:
        return "たった今"
    if sec < 3600:
        return f"{int(sec // 60)}分前"
    if sec < 86400:
        return f"{int(sec // 3600)}時間前"
    return f"{int(sec // 86400)}日前"


class Fetcher(QThread):
    """画面を固めないように、裏で Syncthing にたずねる"""
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, demo):
        super().__init__()
        self.demo = demo

    def run(self):
        if self.demo:
            self.done.emit(st.demo_snapshot())
            return
        if not st.is_installed():
            self.failed.emit("not-installed")
            return
        path = st.find_config()
        if not path:
            self.failed.emit("no-config")
            return
        try:
            key, url = st.read_config(path)
            self.done.emit(st.snapshot(st.Client(key, url)))
        except st.SyncthingError as e:
            self.failed.emit(str(e))
        except Exception as e:  # 思わぬ失敗も画面に出す
            self.failed.emit(f"思わぬエラー：{e}")


def make_table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setAlternatingRowColors(True)
    t.setWordWrap(False)
    h = t.horizontalHeader()
    h.setSectionResizeMode(QHeaderView.ResizeToContents)
    h.setStretchLastSection(True)
    return t


def cell(text, color=None, tip=None):
    it = QTableWidgetItem(text)
    if color is not None:
        it.setForeground(color)
    if tip:
        it.setToolTip(tip)
    return it


class MainWindow(QMainWindow):
    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self.fetcher = None
        self.web_url = "http://127.0.0.1:8384"
        title = f"かよい窓 v{__version__}"
        if demo:
            title += "（お試しモード）"
        self.setWindowTitle(title)
        self.resize(1000, 800)
        self.snap = None
        self.reception = None

        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setSpacing(10)

        # ── 上の帯：動いているか ──
        top = QHBoxLayout()
        self.status_label = QLabel("Syncthing の様子を調べています…")
        f = QFont()
        f.setPointSize(f.pointSize() + 3)
        f.setBold(True)
        self.status_label.setFont(f)
        top.addWidget(self.status_label, 1)
        self.start_btn = QPushButton("▶ Syncthing を起動する")
        self.start_btn.clicked.connect(self.on_start)
        self.start_btn.hide()
        top.addWidget(self.start_btn)
        self.web_btn = QPushButton("🌐 詳しい画面（ブラウザ）")
        self.web_btn.setToolTip("Syncthing 本来の設定画面をブラウザで開きます")
        self.web_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.web_url)))
        top.addWidget(self.web_btn)
        refresh = QPushButton("↻ 今すぐ更新")
        refresh.clicked.connect(self.refresh)
        top.addWidget(refresh)
        lay.addLayout(top)

        # Syncthing が入っていないときの案内
        self.install_box = QGroupBox("Syncthing を入れましょう")
        ib = QVBoxLayout(self.install_box)
        ib.addWidget(QLabel("かよい窓は、同期の仕組みに Syncthing を使います。"
                            "端末を開いて、次のコマンドを貼り付けて Enter を押してください。"))
        row = QHBoxLayout()
        self.install_cmd = QLineEdit("sudo apt install syncthing")
        self.install_cmd.setReadOnly(True)
        row.addWidget(self.install_cmd)
        cp = QPushButton("📋 コピー")
        cp.clicked.connect(lambda: self.copy(self.install_cmd.text(), "コマンドをコピーしました"))
        row.addWidget(cp)
        ib.addLayout(row)
        ib.addWidget(QLabel("入れ終わったら、上の「▶ Syncthing を起動する」を押してください。"))
        self.install_box.hide()
        lay.addWidget(self.install_box)

        # ── タブ：ようす / やりとり ──
        self.tabs = QTabWidget()
        tab1 = QWidget()
        t1 = QVBoxLayout(tab1)
        t1.setContentsMargins(4, 8, 4, 4)

        # ── このパソコンの ID ──
        idbox = QGroupBox("このパソコンの ID（スマホに登録するときに使います）")
        il = QHBoxLayout(idbox)
        self.id_edit = QLineEdit()
        self.id_edit.setReadOnly(True)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.Monospace)
        self.id_edit.setFont(mono)
        il.addWidget(self.id_edit, 1)
        idcp = QPushButton("📋 コピー")
        idcp.clicked.connect(lambda: self.copy(self.id_edit.text(), "ID をコピーしました"))
        il.addWidget(idcp)
        qr = QPushButton("📱 QR コードでスマホを登録")
        qr.clicked.connect(self.on_qr)
        il.addWidget(qr)
        rc = QPushButton("🪄 受付モード（かんたん登録）")
        rc.setToolTip("スマホで QR を読むだけで手順のページが開き、登録は自動で受け入れます")
        rc.clicked.connect(self.on_reception)
        il.addWidget(rc)
        t1.addWidget(idbox)

        # ── 届いている誘い（v0.2） ──
        self.pending_box = QGroupBox("📬 届いている誘い")
        self.pending_box.setStyleSheet("QGroupBox { font-weight: bold; color: #b06000; }")
        self.pending_lay = QVBoxLayout(self.pending_box)
        self.pending_key = None
        self.pending_box.hide()
        lay.addWidget(self.pending_box)

        # ── 機器 ──
        devbox = QGroupBox("つないでいる機器")
        dl = QVBoxLayout(devbox)
        self.dev_table = make_table(["機器", "つながり", "最後につながった", "アドレス"])
        dl.addWidget(self.dev_table)
        self.dev_empty = QLabel(DEV_EMPTY)
        self.dev_empty.setWordWrap(True)
        self.dev_empty.setStyleSheet("color: #5f6368;")
        dl.addWidget(self.dev_empty)
        drow = QHBoxLayout()
        rn = QPushButton("✏ 名前を変える")
        rn.setToolTip("一覧で選んだ機器の名前を変えます")
        rn.clicked.connect(self.on_rename)
        drow.addWidget(rn)
        drow.addStretch(1)
        dl.addLayout(drow)
        t1.addWidget(devbox, 2)

        # ── フォルダ ──
        fbox = QGroupBox("同期しているフォルダ（ダブルクリックで開きます・クリックで選んで設定を変えられます）")
        fl = QVBoxLayout(fbox)
        self.f_table = make_table(["フォルダ", "向き", "様子", "共有している相手",
                                   "大きさ", "消したときの備え", "場所"])
        self.f_table.cellDoubleClicked.connect(self.open_folder)
        fl.addWidget(self.f_table)
        self.f_empty = QLabel(FOLDER_EMPTY)
        self.f_empty.setWordWrap(True)
        self.f_empty.setStyleSheet("color: #5f6368;")
        fl.addWidget(self.f_empty)
        frow = QHBoxLayout()
        nf = QPushButton("＋ フォルダを作る")
        nf.clicked.connect(self.on_new_folder)
        frow.addWidget(nf)
        fs = QPushButton("⚙ 設定を変える")
        fs.setToolTip("一覧で選んだフォルダの向き・共有相手・ゴミ箱を変えます")
        fs.clicked.connect(self.on_folder_settings)
        frow.addWidget(fs)
        frow.addStretch(1)
        fl.addLayout(frow)
        t1.addWidget(fbox, 3)

        self.tabs.addTab(tab1, "📋 ようす")
        self.exchange = ExchangeTab(self, demo)
        self.tabs.addTab(self.exchange, "🎁 やりとり（送る・届いたもの）")
        self.tabs.currentChanged.connect(self.on_tab)
        lay.addWidget(self.tabs, 1)

        self.setCentralWidget(root)
        self.statusBar().showMessage("準備中…")

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REFRESH_MS)
        QTimer.singleShot(0, self.refresh)

    # ── 動き ──
    def copy(self, text, msg):
        if text:
            QApplication.clipboard().setText(text)
            self.statusBar().showMessage(msg, 3000)

    def refresh(self):
        if self.fetcher is not None and self.fetcher.isRunning():
            return
        self.fetcher = Fetcher(self.demo)
        self.fetcher.done.connect(self.show_snapshot)
        self.fetcher.failed.connect(self.show_failure)
        self.fetcher.start()

    def on_start(self):
        ok, msg = st.start_syncthing()
        if ok:
            self.statusBar().showMessage(msg, 8000)
            QTimer.singleShot(2500, self.refresh)
        else:
            QMessageBox.warning(self, "かよい窓", msg)

    def open_folder(self, row, _col):
        item = self.f_table.item(row, 6)
        if not item:
            return
        path = os.path.expanduser(item.text())
        if os.path.isdir(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            self.statusBar().showMessage("そのフォルダはまだこのパソコンにありません", 4000)

    def set_status(self, text, color):
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color: {color.name()};")

    def show_failure(self, msg):
        self.install_box.setVisible(msg == "not-installed")
        if msg == "not-installed":
            self.set_status("● Syncthing が入っていません", RED)
            self.start_btn.show()
        elif msg == "no-config":
            self.set_status("● Syncthing はまだ一度も起動していません", ORANGE)
            self.start_btn.show()
        else:
            self.set_status("● " + msg, RED)
            self.start_btn.setVisible("動いていない" in msg)
        self.web_btn.setEnabled(False)
        self.snap = None
        self.show_pending([])
        # 動いていないときは一覧を隠して、その理由を書く
        waiting = "Syncthing が動き出すと、ここに表示されます。"
        for table, label in ((self.dev_table, self.dev_empty), (self.f_table, self.f_empty)):
            table.setRowCount(0)
            table.hide()
            label.setText(waiting)
            label.show()
        self.statusBar().showMessage("最終確認：" + time.strftime("%H:%M:%S"))

    def show_snapshot(self, s):
        self.snap = s
        self.exchange.update_snapshot(s)
        pend = s.get("pending", [])
        if self.reception is not None:
            self.reception.handle_snapshot(s)
            done = {a[0] for a in self.reception.accepted}
            pend = [p for p in pend if not (p["kind"] == "device" and p["device_id"] in done)]
        self.show_pending(pend)
        self.install_box.hide()
        self.start_btn.hide()
        self.web_btn.setEnabled(not self.demo)
        ver = f"（{s['version']}）" if s.get("version") else ""
        self.set_status(f"● Syncthing は動いています {ver}", GREEN)
        if self.id_edit.text() != s["my_id"]:
            self.id_edit.setText(s["my_id"])

        # 機器
        devs = s["devices"]
        self.dev_table.setRowCount(len(devs))
        for r, d in enumerate(devs):
            if d["paused"]:
                conn = cell("⏸ 一時停止中", GRAY)
            elif d["connected"]:
                conn = cell("🟢 つながっています", GREEN)
            else:
                conn = cell("⚪ つながっていません", GRAY,
                            "スマホの Syncthing が止まっているか、同じ Wi-Fi にいない可能性があります")
            seen = "いま" if d["connected"] else ago(d["last_seen"])
            self.dev_table.setItem(r, 0, cell(d["name"], tip=d["id"]))
            self.dev_table.setItem(r, 1, conn)
            self.dev_table.setItem(r, 2, cell(seen))
            self.dev_table.setItem(r, 3, cell(d["address"] or "—"))
        self.dev_table.setVisible(bool(devs))
        self.dev_empty.setText(DEV_EMPTY)
        self.dev_empty.setVisible(not devs)

        # フォルダ
        fs = s["folders"]
        self.f_table.setRowCount(len(fs))
        for r, f in enumerate(fs):
            state = f["state"] or "unknown"
            text = STATE.get(state, state)
            color = GREEN if state == "idle" else (RED if state in ("error", "stopped") else ORANGE)
            if f["paused"]:
                text, color = "⏸ 一時停止中", GRAY
            elif state.startswith("sync") and f["global_bytes"]:
                pct = 100 * (f["global_bytes"] - f["need_bytes"]) / f["global_bytes"]
                text += f"  {pct:.0f}%（残り {f['need_files']} 件・{human_bytes(f['need_bytes'])}）"
            tip = f["error"] or None
            ver = f["versioning"]
            ver_item = cell(VERSIONING.get(ver, ver), ORANGE if ver == "" else None,
                            "消したファイルを戻せません。「⚙ 設定を変える」でゴミ箱をオンにできます" if ver == "" else None)
            home = os.path.expanduser("~")
            path = f["path"]
            if path.startswith(home):
                path = "~" + path[len(home):]
            self.f_table.setItem(r, 0, cell(f["label"], tip=f"ID: {f['id']}"))
            self.f_table.setItem(r, 1, cell(DIRECTION.get(f["type"], f["type"])))
            self.f_table.setItem(r, 2, cell(text, color, tip))
            self.f_table.setItem(r, 3, cell("、".join(f["shared"]) or "（まだ誰とも共有していません）"))
            self.f_table.setItem(r, 4, cell(f"{human_bytes(f['global_bytes'])}（{f['global_files']} 件）"))
            self.f_table.setItem(r, 5, ver_item)
            self.f_table.setItem(r, 6, cell(path))
        self.f_table.setVisible(bool(fs))
        self.f_empty.setText(FOLDER_EMPTY)
        self.f_empty.setVisible(not fs)

        self.statusBar().showMessage("最終確認：" + time.strftime("%H:%M:%S")
                                     + "　（3秒ごとに自動で更新します）")

    # ───────── v0.3：やりとり ─────────
    def mark_new_arrivals(self, n):
        if self.tabs.currentIndex() != 1:
            self.new_count = getattr(self, "new_count", 0) + n
            self.tabs.setTabText(1, f"🎁 やりとり（新着 {self.new_count}）")

    def on_tab(self, i):
        if i == 1:
            self.new_count = 0
            self.tabs.setTabText(1, "🎁 やりとり（送る・届いたもの）")

    def closeEvent(self, e):
        self.exchange.watcher.stop()
        self.timer.stop()
        if self.fetcher is not None:
            self.fetcher.wait(3000)
        super().closeEvent(e)

    # ───────── v0.2：操作 ─────────
    def client(self):
        if self.demo:
            QMessageBox.information(self, "かよい窓", "お試しモードなので、実際には変更しません。")
            return None
        try:
            return st.connect()
        except st.SyncthingError as e:
            QMessageBox.warning(self, "かよい窓", str(e))
            return None

    def run(self, fn, done_msg):
        """Syncthing に変更を頼む。失敗したら日本語で知らせる"""
        try:
            fn()
        except st.SyncthingError as e:
            QMessageBox.warning(self, "かよい窓", f"うまくいきませんでした。\n{e}")
            return False
        except OSError as e:
            QMessageBox.warning(self, "かよい窓", f"フォルダを作れませんでした。\n{e}")
            return False
        self.statusBar().showMessage(done_msg, 6000)
        self.pending_key = None
        QTimer.singleShot(500, self.refresh)
        return True

    def show_pending(self, items):
        key = tuple(sorted((i["kind"], i.get("device_id"), i.get("folder_id", "")) for i in items))
        if key == self.pending_key:
            return
        self.pending_key = key
        while self.pending_lay.count():
            it = self.pending_lay.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
            elif it.layout():
                lay = it.layout()
                while lay.count():
                    sub = lay.takeAt(0).widget()
                    if sub:
                        sub.deleteLater()
        for i in items:
            row = QHBoxLayout()
            if i["kind"] == "device":
                text = (f"📱 新しい機器「{i['name']}」が、このパソコンとつながりたがっています"
                        + (f"（{i['address']}）" if i.get("address") else ""))
            else:
                text = f"📁 {i['device_name']} から「{i['label']}」フォルダの共有の誘いが届いています"
            lab = QLabel(text)
            lab.setWordWrap(True)
            lab.setStyleSheet("font-weight: normal; color: palette(text);")
            row.addWidget(lab, 1)
            ok = QPushButton("✔ 受け入れる")
            ok.clicked.connect(lambda _=False, it=i: self.on_accept(it))
            row.addWidget(ok)
            no = QPushButton("今回は断る")
            no.clicked.connect(lambda _=False, it=i: self.on_ignore(it))
            row.addWidget(no)
            self.pending_lay.addLayout(row)
        self.pending_box.setVisible(bool(items))

    def on_accept(self, i):
        if i["kind"] == "device":
            name, ok = QInputDialog.getText(self, "機器を受け入れる",
                                            "この機器の名前（例：自分のスマホ、兄のスマホ）", text=i["name"])
            if not ok or not name.strip():
                return
            c = self.client()
            if c:
                self.run(lambda: st.accept_device(c, i["device_id"], name.strip()),
                         f"「{name.strip()}」を登録しました")
            return
        d = dialogs.AcceptFolderDialog(self, i["label"], i["device_name"])
        if d.exec() != dialogs.QDialog.Accepted:
            return
        label, path, ftype, trash = d.values()
        if not label or not path:
            QMessageBox.warning(self, "かよい窓", "名前と置き場所を入れてください。")
            return
        c = self.client()
        if c:
            self.run(lambda: st.add_folder(c, i["folder_id"], label, path, ftype, [i["device_id"]], trash),
                     f"「{label}」を受け入れました。同期が始まります")

    def on_ignore(self, i):
        c = self.client()
        if not c:
            return
        if i["kind"] == "device":
            self.run(lambda: st.ignore_device(c, i["device_id"]), "誘いを断りました（また誘われると表示されます）")
        else:
            self.run(lambda: st.ignore_folder(c, i["folder_id"], i["device_id"]),
                     "誘いを断りました（また誘われると表示されます）")

    def on_reception(self):
        if not self.snap:
            QMessageBox.information(self, "かよい窓", "Syncthing が動き出してから使えます。")
            return
        if self.reception is not None:
            self.reception.raise_()
            return
        self.reception = ReceptionDialog(self, self.snap, self.demo)
        self.reception.show()

    def on_qr(self):
        if not self.id_edit.text():
            QMessageBox.information(self, "かよい窓", "Syncthing が動き出してから使えます。")
            return
        dialogs.QrDialog(self, self.id_edit.text()).exec()

    def selected(self, table, rows):
        r = table.currentRow()
        if r < 0 or r >= len(rows):
            return None
        return rows[r]

    def on_rename(self):
        if not self.snap:
            return
        d = self.selected(self.dev_table, self.snap["devices"])
        if not d:
            QMessageBox.information(self, "かよい窓", "名前を変える機器を、一覧でクリックして選んでください。")
            return
        name, ok = QInputDialog.getText(self, "名前を変える", "新しい名前", text=d["name"])
        if ok and name.strip() and name.strip() != d["name"]:
            c = self.client()
            if c:
                self.run(lambda: st.rename_device(c, d["id"], name.strip()), f"「{name.strip()}」に変えました")

    def on_folder_settings(self):
        if not self.snap:
            return
        f = self.selected(self.f_table, self.snap["folders"])
        if not f:
            QMessageBox.information(self, "かよい窓", "設定を変えるフォルダを、一覧でクリックして選んでください。")
            return
        d = dialogs.FolderSettingsDialog(self, f, self.snap["devices"])
        if d.exec() != dialogs.QDialog.Accepted:
            return
        ftype, ids, trash = d.values()
        c = self.client()
        if c:
            self.run(lambda: st.update_folder(c, f["id"], ftype, ids, trash), f"「{f['label']}」の設定を保存しました")

    def on_new_folder(self):
        if not self.snap:
            QMessageBox.information(self, "かよい窓", "Syncthing が動き出してから使えます。")
            return
        d = dialogs.NewFolderDialog(self, self.snap["devices"])
        if d.exec() != dialogs.QDialog.Accepted:
            return
        label, path, ftype, ids, trash = d.values()
        if not label or not path:
            QMessageBox.warning(self, "かよい窓", "名前と置き場所を入れてください。")
            return
        c = self.client()
        if c:
            msg = f"「{label}」を作りました"
            if ids:
                msg += "。スマホの Syncthing-Fork で誘いを受け入れてください"
            self.run(lambda: st.add_folder(c, st.new_folder_id(), label, path, ftype, ids, trash), msg)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("かよい窓")
    app.setDesktopFileName("kayoimado")
    icon = os.path.join(os.path.dirname(__file__), "kayoimado.svg")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    w = MainWindow(demo="--demo" in sys.argv)
    w.show()
    return app.exec()
