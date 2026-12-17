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
from PySide6.QtGui import QDesktopServices, QFont, QIcon, QColor, QAction
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QGroupBox, QTableWidget, QTableWidgetItem, QHeaderView,
    QLineEdit, QMessageBox, QAbstractItemView, QInputDialog, QTabWidget,
    QSystemTrayIcon, QMenu,
)

from . import __version__
from . import syncthing as st
from . import dialogs
from .exchange import ExchangeTab
from .reception import ReceptionDialog, FolderGuideDialog
from . import safety
from . import extras
from . import backup
from . import i18n
from .exchange import notify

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
        self.settings = extras.Settings()
        self.watch_mtimes = {}
        self.low_disk_told = False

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
        away = QPushButton("🌍 外出先・電池")
        away.setToolTip("家の外でも同期するか、スマホの通信量と電池を守る設定の案内")
        away.clicked.connect(lambda: extras.AwayDialog(self, self.demo).exec())
        top.addWidget(away)
        bk = QPushButton("💾 保存・復元")
        bk.setToolTip("Ubuntu を入れ直すときのために、設定を 1 つのファイルに保存・復元します")
        bk.clicked.connect(lambda: backup.BackupDialog(self, self.demo).exec())
        top.addWidget(bk)
        lang = QPushButton("🔤 日本語" if i18n.LANG == "en" else "🔤 English")
        lang.setToolTip("Switch the language (restart KayoiMado to apply) / 画面の言語を切りかえます")
        lang.clicked.connect(self.toggle_language)
        top.addWidget(lang)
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
        self.dev_table.itemSelectionChanged.connect(self.update_pause_labels)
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
        self.dev_pause_btn = QPushButton("⏸ 一時停止")
        self.dev_pause_btn.setToolTip("選んだ機器との同期を一時的に止めます（もう一度押すと再開）")
        self.dev_pause_btn.clicked.connect(self.on_pause_device)
        drow.addWidget(self.dev_pause_btn)
        rm = QPushButton("🗑 この機器を外す")
        rm.setToolTip("スマホを買い替えたときなど、登録を消します（ファイルは消えません）")
        rm.clicked.connect(self.on_remove_device)
        drow.addWidget(rm)
        drow.addStretch(1)
        dl.addLayout(drow)
        t1.addWidget(devbox, 2)

        # ── フォルダ ──
        fbox = QGroupBox("同期しているフォルダ（ダブルクリックで開きます・クリックで選んで設定を変えられます）")
        fl = QVBoxLayout(fbox)
        self.f_table = make_table(["フォルダ", "向き", "様子", "共有している相手",
                                   "大きさ", "消したときの備え", "場所"])
        self.f_table.cellDoubleClicked.connect(self.open_folder)
        self.f_table.itemSelectionChanged.connect(self.update_pause_labels)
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
        self.f_pause_btn = QPushButton("⏸ 一時停止")
        self.f_pause_btn.setToolTip("選んだフォルダの同期を一時的に止めます（もう一度押すと再開）")
        self.f_pause_btn.clicked.connect(self.on_pause_folder)
        frow.addWidget(self.f_pause_btn)
        rmf = QPushButton("🗑 同期をやめる")
        rmf.setToolTip("選んだフォルダの同期をやめます（PC の中のファイルは消えません）")
        rmf.clicked.connect(self.on_remove_folder)
        frow.addWidget(rmf)
        pg = QPushButton("📱 スマホの保存先")
        pg.setToolTip("スマホで QR を読むと、フォルダごとの保存先の住所をコピーできるページが開きます")
        pg.clicked.connect(self.on_folder_guide)
        frow.addWidget(pg)
        rs = QPushButton("🛟 消したファイルを戻す")
        rs.clicked.connect(self.on_restore)
        frow.addWidget(rs)
        self.conflict_btn = QPushButton("⚠ 食い違い")
        self.conflict_btn.setToolTip("両方で同じファイルを変えたときにできる「食い違い版」を調べて、どちらを残すか選びます")
        self.conflict_btn.clicked.connect(self.on_conflicts)
        frow.addWidget(self.conflict_btn)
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

        # おまかせ（片付け・見張るファイル・空き容量）を30秒ごとに（v0.6）
        self.disk_label = QLabel()
        self.statusBar().addPermanentWidget(self.disk_label)
        self.auto_timer = QTimer(self)
        self.auto_timer.timeout.connect(self.run_automation)
        self.auto_timer.start(30 * 1000)
        QTimer.singleShot(6000, self.run_automation)

        # 食い違いを裏で数える（起動の少しあとと、10分ごと）
        self.conflict_scanner = safety.ConflictScanner()
        self.conflict_scanner.counted.connect(self.show_conflict_count)
        self.conflict_timer = QTimer(self)
        self.conflict_timer.timeout.connect(self.scan_conflicts)
        self.conflict_timer.start(10 * 60 * 1000)
        QTimer.singleShot(8000, self.scan_conflicts)

        # トレイ常駐（v0.5）
        self.really_quit = False
        self.notified_pending = set()
        self.first_pending = True
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.setup_tray()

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

    def toggle_language(self):
        new = "ja" if i18n.LANG == "en" else "en"
        self.settings.data["language"] = new
        self.settings.save()
        QMessageBox.information(
            self, "KayoiMado",
            "かよい窓を起動し直すと、日本語の画面になります。" if new == "ja"
            else "Restart KayoiMado to switch to English.\n（起動し直すと英語の画面になります）")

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
        if self.tray:
            self.tray.setToolTip("かよい窓：Syncthing が動いていません")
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
        self.update_tray(s)
        QTimer.singleShot(0, self.update_pause_labels)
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
            ver_text = VERSIONING.get(ver, ver)
            if f.get("ignore_delete"):
                ver_text = "🛡 消しても残す" + ("・" + ver_text if ver else "")
            ver_item = cell(ver_text, ORANGE if ver == "" and not f.get("ignore_delete") else None,
                            "相手が消しても、このPCには残します" if f.get("ignore_delete") else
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
        if self.tray is not None and not self.really_quit:
            # 閉じてもトレイに残って、見張りを続ける
            e.ignore()
            self.hide()
            if not getattr(self, "told_tray", False):
                self.told_tray = True
                self.tray.showMessage("かよい窓", "かよい窓は画面の上のアイコンに残って、届いたものを見張っています。"
                                      "終わるときはアイコンのメニューから「終了」を選んでください。",
                                      QSystemTrayIcon.Information, 6000)
            return
        self.exchange.watcher.stop()
        self.timer.stop()
        if self.fetcher is not None:
            self.fetcher.wait(3000)
        super().closeEvent(e)

    # ───────── v0.5：トレイ常駐・自動起動 ─────────
    def setup_tray(self):
        icon = QIcon.fromTheme("kayoimado", QIcon(os.path.join(os.path.dirname(__file__), "kayoimado.svg")))
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("かよい窓")
        menu = QMenu()
        a_open = QAction("かよい窓を開く", menu)
        a_open.triggered.connect(self.show_window)
        menu.addAction(a_open)
        a_rc = QAction("🪄 受付モード（かんたん登録）", menu)
        a_rc.triggered.connect(lambda: (self.show_window(), self.on_reception()))
        menu.addAction(a_rc)
        a_ex = QAction("🎁 やりとり", menu)
        a_ex.triggered.connect(lambda: (self.show_window(), self.tabs.setCurrentIndex(1)))
        menu.addAction(a_ex)
        menu.addSeparator()
        self.a_auto = QAction("ログインしたら自動で起動する", menu)
        self.a_auto.setCheckable(True)
        self.a_auto.setChecked(os.path.exists(AUTOSTART_FILE))
        self.a_auto.toggled.connect(self.set_autostart)
        menu.addAction(self.a_auto)
        menu.addSeparator()
        a_quit = QAction("終了", menu)
        a_quit.triggered.connect(self.quit_app)
        menu.addAction(a_quit)
        self.tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.show_window()
                                    if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.show()
        QApplication.instance().setQuitOnLastWindowClosed(False)

    def show_window(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self.really_quit = True
        self.close()
        QApplication.instance().quit()

    def update_tray(self, s):
        if not self.tray:
            return
        syncing = [f["label"] for f in s["folders"] if (f["state"] or "").startswith("sync")]
        online = [d["name"] for d in s["devices"] if d["connected"]]
        text = "かよい窓：" + (f"同期中（{'、'.join(syncing)}）" if syncing else "同期済み")
        if online:
            text += "\nつながっている機器：" + "、".join(online)
        self.tray.setToolTip(text)

    def set_autostart(self, on):
        try:
            if on:
                os.makedirs(os.path.dirname(AUTOSTART_FILE), exist_ok=True)
                with open(AUTOSTART_FILE, "w", encoding="utf-8") as f:
                    f.write(autostart_entry())
                self.statusBar().showMessage("ログインしたら、かよい窓がトレイで自動的に起動します", 6000)
            elif os.path.exists(AUTOSTART_FILE):
                os.remove(AUTOSTART_FILE)
                self.statusBar().showMessage("自動起動をやめました", 6000)
        except OSError as e:
            QMessageBox.warning(self, "かよい窓", f"自動起動の設定ができませんでした。\n{e}")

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

    def notify_pending(self, items):
        """新しく届いた誘いを、デスクトップに知らせる"""
        for i in items:
            k = (i["kind"], i.get("device_id"), i.get("folder_id", ""))
            if k in self.notified_pending:
                continue
            self.notified_pending.add(k)
            if self.reception is not None and i["kind"] == "device":
                continue  # 受付モード中は自動で受け入れるので知らせない
            if i["kind"] == "device":
                notify("新しい機器からの誘い", f"「{i['name']}」がつながりたがっています。かよい窓で受け入れてください")
            else:
                notify("フォルダの共有の誘い", f"{i['device_name']} から「{i['label']}」の誘いが届いています")

    def show_pending(self, items):
        if not self.demo:
            self.notify_pending(items)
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
        d = dialogs.AcceptFolderDialog(self, i["label"], i["device_name"], st.hinted_type(i["folder_id"]))
        if d.exec() != dialogs.QDialog.Accepted:
            return
        label, path, ftype, trash = d.values()
        if not label or not path:
            QMessageBox.warning(self, "かよい窓", "名前と置き場所を入れてください。")
            return
        c = self.client()
        if c:
            keep = d.keep_deleted()
            self.run(lambda: st.add_folder(c, i["folder_id"], label, path, ftype, [i["device_id"]], trash, keep),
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

    # ───────── v0.6：おまかせ ─────────
    def run_automation(self):
        # 空き容量
        try:
            free, total = extras.free_space()
            low = extras.is_low(free, total)
            self.disk_label.setText(("⚠ " if low else "💽 ") + f"空き {human_bytes(free)}")
            self.disk_label.setStyleSheet("color: #c5221f; font-weight: bold;" if low else "color: #5f6368;")
            if low and not self.low_disk_told:
                self.low_disk_told = True
                notify("パソコンの空き容量が少なくなっています",
                       f"残り {human_bytes(free)} です。写真の同期などで足りなくなる前に整理してください")
            elif not low:
                self.low_disk_told = False
        except OSError:
            pass
        if not self.snap or self.demo:
            return
        for f in self.snap["folders"]:
            cfg = self.settings.folder(f["id"])
            if not cfg or f["paused"]:
                continue
            # 見張るファイル（APK など）
            if cfg.get("watch"):
                try:
                    m, dest = extras.check_watch(cfg["watch"], f["path"], self.watch_mtimes.get(f["id"]))
                    self.watch_mtimes[f["id"]] = m
                    if dest:
                        name = os.path.basename(dest)
                        notify("新しい版を配布フォルダに入れました", f"「{f['label']}」に {name}")
                        self.statusBar().showMessage(f"📦 「{f['label']}」に {name} を入れました", 10000)
                        self.exchange.record_sent(f, [name])
                except OSError as e:
                    self.statusBar().showMessage(f"見張るファイルをコピーできませんでした：{e}", 8000)
            # 古いファイルの片付け
            if cfg.get("keep"):
                n = extras.cleanup_folder(f["path"], int(cfg["keep"]))
                if n:
                    self.statusBar().showMessage(f"🧹 「{f['label']}」の古いファイルを {n} 件片付けました（ゴミ箱へ）", 8000)

    # ───────── v0.5：外す・一時停止 ─────────
    def update_pause_labels(self):
        if not self.snap:
            return
        d = self.selected(self.dev_table, self.snap["devices"])
        self.dev_pause_btn.setText("▶ 再開" if d and d["paused"] else "⏸ 一時停止")
        f = self.selected(self.f_table, self.snap["folders"])
        self.f_pause_btn.setText("▶ 再開" if f and f["paused"] else "⏸ 一時停止")

    def on_remove_device(self):
        if not self.snap:
            return
        d = self.selected(self.dev_table, self.snap["devices"])
        if not d:
            QMessageBox.information(self, "かよい窓", "外す機器を、一覧でクリックして選んでください。")
            return
        if QMessageBox.question(
                self, "この機器を外す",
                f"「{d['name']}」の登録を外しますか？\n\n"
                "・この機器とは、もう同期しなくなります\n"
                "・PC とスマホにあるファイルは、どちらも消えません\n"
                "・また使うときは、受付モードで登録し直せます") != QMessageBox.Yes:
            return
        c = self.client()
        if c:
            self.run(lambda: st.remove_device(c, d["id"]), f"「{d['name']}」を外しました")

    def on_pause_device(self):
        if not self.snap:
            return
        d = self.selected(self.dev_table, self.snap["devices"])
        if not d:
            QMessageBox.information(self, "かよい窓", "機器を、一覧でクリックして選んでください。")
            return
        c = self.client()
        if c:
            pause = not d["paused"]
            self.run(lambda: st.pause_device(c, d["id"], pause),
                     f"「{d['name']}」との同期を" + ("一時停止しました" if pause else "再開しました"))

    def on_remove_folder(self):
        if not self.snap:
            return
        f = self.selected(self.f_table, self.snap["folders"])
        if not f:
            QMessageBox.information(self, "かよい窓", "同期をやめるフォルダを、一覧でクリックして選んでください。")
            return
        who = "、".join(f["shared"]) or "（共有している相手なし）"
        if QMessageBox.question(
                self, "このフォルダの同期をやめる",
                f"「{f['label']}」の同期をやめますか？\n\n"
                f"場所：{dialogs.tilde(f['path'])}\n共有している相手：{who}\n\n"
                "・PC の中のファイルは消えません（フォルダはそのまま残ります）\n"
                "・スマホの中のファイルも消えません\n"
                "・スマホの Syncthing-Fork にはフォルダが残るので、いらなければスマホ側でも削除してください\n"
                "・スマホ側で残したままだと、また「共有の誘い」が届くことがあります（そのときは［今回は断る］で大丈夫です）"
        ) != QMessageBox.Yes:
            return
        c = self.client()
        if c:
            self.run(lambda: st.remove_folder(c, f["id"]), f"「{f['label']}」の同期をやめました（ファイルはそのまま残っています）")

    def on_pause_folder(self):
        if not self.snap:
            return
        f = self.selected(self.f_table, self.snap["folders"])
        if not f:
            QMessageBox.information(self, "かよい窓", "フォルダを、一覧でクリックして選んでください。")
            return
        c = self.client()
        if c:
            pause = not f["paused"]
            self.run(lambda: st.pause_folder(c, f["id"], pause),
                     f"「{f['label']}」の同期を" + ("一時停止しました" if pause else "再開しました"))

    # ───────── v0.5：安心機能 ─────────
    def on_folder_guide(self):
        if not self.snap:
            QMessageBox.information(self, "かよい窓", "Syncthing が動き出してから使えます。")
            return
        FolderGuideDialog(self, self.snap, self.demo).show()

    def on_restore(self):
        if not self.snap:
            return
        safety.RestoreDialog(self, self.snap["folders"], self.f_table.currentRow()).exec()

    def on_conflicts(self):
        if not self.snap:
            return
        safety.ConflictDialog(self, self.snap["folders"]).exec()
        self.scan_conflicts()

    def scan_conflicts(self):
        if self.snap and not self.demo:
            self.conflict_scanner.scan([f["path"] for f in self.snap["folders"]])

    def show_conflict_count(self, n):
        self.conflict_btn.setText(f"⚠ 食い違い（{n}件）" if n else "⚠ 食い違い")
        self.conflict_btn.setStyleSheet("color: #c5221f; font-weight: bold;" if n else "")
        if n and n != getattr(self, "last_conflicts", 0):
            notify("食い違いが見つかりました", f"{n}件のファイルで、どちらを残すか選んでください")
        self.last_conflicts = n

    def on_folder_settings(self):
        if not self.snap:
            return
        f = self.selected(self.f_table, self.snap["folders"])
        if not f:
            QMessageBox.information(self, "かよい窓", "設定を変えるフォルダを、一覧でクリックして選んでください。")
            return
        d = dialogs.FolderSettingsDialog(self, f, self.snap["devices"], self.settings.folder(f["id"]))
        if d.exec() != dialogs.QDialog.Accepted:
            return
        label, ftype, ids, trash = d.values()
        label = label or f["label"]
        extra = d.extra()
        if extra["watch"] and not os.path.isfile(extra["watch"]):
            QMessageBox.information(self, "かよい窓", "見張るファイルがまだありません。できたら自動で入れ始めます。")
        self.settings.set_folder(f["id"], extra)
        self.watch_mtimes.pop(f["id"], None)
        c = self.client()
        if c:
            keep = d.keep_deleted()
            self.run(lambda: st.update_folder(c, f["id"], ftype, ids, trash,
                                              label if label != f["label"] else None, keep),
                     f"「{label}」の設定を保存しました")
            QTimer.singleShot(1500, self.run_automation)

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
            self.run(lambda: st.add_folder(c, st.new_folder_id(ftype), label, path, ftype, ids, trash), msg)


AUTOSTART_FILE = os.path.join(os.path.expanduser("~"), ".config", "autostart", "kayoimado.desktop")


def autostart_entry():
    """ログイン時に起動するための .desktop の中身"""
    import shutil
    if shutil.which("kayoimado"):
        cmd = "kayoimado --tray"
    else:  # ソースから動かしている場合
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cmd = f'env PYTHONPATH="{here}" python3 -m kayoimado --tray'
    return ("[Desktop Entry]\nType=Application\nName=KayoiMado\nName[ja]=かよい窓\n"
            f"Exec={cmd}\nIcon=kayoimado\nTerminal=false\n"
            "X-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=10\n")


def main():
    i18n.choose(sys.argv, extras.Settings().data.get("language"))
    code = backup.cli(sys.argv[1:])
    if code is not None:
        return code
    app = QApplication(sys.argv)
    i18n.install(app)
    app.setApplicationName("kayoimado")
    app.setDesktopFileName("kayoimado")
    icon = os.path.join(os.path.dirname(__file__), "kayoimado.svg")
    app.setWindowIcon(QIcon.fromTheme("kayoimado", QIcon(icon)))
    w = MainWindow(demo="--demo" in sys.argv)
    if "--tray" in sys.argv and w.tray is not None:
        pass  # トレイだけで静かに起動
    else:
        w.show()
    return app.exec()
