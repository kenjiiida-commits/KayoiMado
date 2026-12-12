"""かよい窓 v0.3「やりとり」：送る・届いたもの・お知らせ

- 送る：ファイルをドラッグ＆ドロップすると、選んだ共有フォルダにコピーする。
  Syncthing がそれを相手（兄のスマホなど）に運ぶ。
- 届いたもの：相手から届いたファイルを見張って、一覧（受け取り箱）に並べ、通知を出す。
"""
import json
import os
import shutil
import subprocess
import threading
import time

from PySide6.QtCore import Qt, QObject, Signal, QUrl, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QGroupBox, QListWidget, QListWidgetItem, QFileDialog, QMessageBox, QFrame,
    QTabWidget,
)

from . import syncthing as st
from .dialogs import tilde
from . import extras

DATA_DIR = os.path.join(os.path.expanduser("~"), ".local", "share", "kayoimado")
RECEIVED_FILE = os.path.join(DATA_DIR, "received.json")
SENT_FILE = os.path.join(DATA_DIR, "sent.json")
MAX_RECEIVED = 300


# ───────── お知らせ ─────────

def notify(title, body):
    """デスクトップの通知を出す（notify-send が無ければ何もしない）"""
    from .i18n import T
    title, body = T(title), T(body)
    if shutil.which("notify-send"):
        try:
            subprocess.Popen(["notify-send", "-a", "かよい窓", "-i", "kayoimado", title, body],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            pass
    return False


# ───────── 受け取り箱の記録 ─────────

class ReceivedStore:
    def __init__(self, path=RECEIVED_FILE):
        self.path = path
        self.items = []
        try:
            with open(path, encoding="utf-8") as f:
                self.items = json.load(f)
        except (OSError, ValueError):
            self.items = []

    def add(self, entries):
        self.items = (entries + self.items)[:MAX_RECEIVED]
        self.save()

    def clear(self):
        self.items = []
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.items, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass


# ───────── 届いたファイルの見張り番 ─────────

class Watcher(QObject):
    """裏で Syncthing のイベントを待ち、相手から届いたファイルを知らせる"""
    arrived = Signal(list)   # [{folder, item}]

    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self._stop = False
        t = threading.Thread(target=self._loop, daemon=True)
        t.start()

    def stop(self):
        self._stop = True

    def _loop(self):
        if self.demo:
            n = 0
            while not self._stop:
                time.sleep(25)
                n += 1
                self.arrived.emit([{"folder": "ani", "item": f"過去問メモ{n}.pdf"},
                                   {"folder": "ani", "item": f"写真/旭川{n}.jpg"}])
            return
        since = None
        client = None
        while not self._stop:
            try:
                if client is None:
                    client = st.long_client(timeout=35)
                if since is None:
                    since = st.latest_event_id(client)   # 昔の出来事は知らせない
                since, items = st.wait_items(client, since, timeout=20)
                got = [{"folder": d.get("folder", ""), "item": d.get("item", "")}
                       for d in items
                       if not d.get("error") and d.get("type") == "file"
                       and d.get("action") == "update"]
                if got:
                    self.arrived.emit(got)
            except st.SyncthingError:
                client = None
                since = None
                time.sleep(5)
            except Exception:
                time.sleep(5)


# ───────── 送る ─────────

class DropArea(QFrame):
    dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.StyledPanel)
        self.setMinimumHeight(110)
        self._normal = "QFrame { border: 2px dashed #9aa0a6; border-radius: 10px; }"
        self._hover = "QFrame { border: 2px dashed #e95420; border-radius: 10px; background: #fdeee8; }"
        self.setStyleSheet(self._normal)
        lay = QVBoxLayout(self)
        lab = QLabel("📥 ここにファイルをドラッグ＆ドロップすると送ります")
        lab.setAlignment(Qt.AlignCenter)
        lab.setStyleSheet("border: none; font-size: 15px; background: transparent;")
        lay.addWidget(lab)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            self.setStyleSheet(self._hover)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.setStyleSheet(self._normal)

    def dropEvent(self, e):
        self.setStyleSheet(self._normal)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)


def unique_path(folder, name):
    """同じ名前があれば「名前 (2).拡張子」にする"""
    base, ext = os.path.splitext(name)
    p = os.path.join(folder, name)
    n = 2
    while os.path.exists(p):
        p = os.path.join(folder, f"{base} ({n}){ext}")
        n += 1
    return p


class Copier(QObject):
    done = Signal(int, str, list)   # 件数, エラー（空なら成功）, 入れた名前

    def run(self, paths, dest):
        def work():
            count = 0
            names = []
            try:
                os.makedirs(dest, exist_ok=True)
                for src in paths:
                    name = os.path.basename(src.rstrip("/"))
                    target = unique_path(dest, name)
                    if os.path.isdir(src):
                        shutil.copytree(src, target)
                    else:
                        shutil.copy2(src, target)
                    names.append(os.path.basename(target))
                    count += 1
                self.done.emit(count, "", names)
            except OSError as e:
                self.done.emit(count, str(e), names)
        threading.Thread(target=work, daemon=True).start()


# ───────── 「やりとり」タブ ─────────

class ExchangeTab(QWidget):
    def __init__(self, window, demo=False):
        super().__init__()
        self.win = window
        self.demo = demo
        self.snap = None
        self.store = ReceivedStore()
        self.sent = ReceivedStore(SENT_FILE)
        self.pending_batch = []
        self.awaiting = []   # 送ったもののうち、相手に届くのを待っているもの（v0.5）
        self.copier = Copier()
        self.copier.done.connect(self.copy_done)

        lay = QVBoxLayout(self)

        # 送る
        sbox = QGroupBox("送る")
        sl = QVBoxLayout(sbox)
        row = QHBoxLayout()
        row.addWidget(QLabel("送り先："))
        self.target = QComboBox()
        self.target.setMinimumWidth(380)
        row.addWidget(self.target, 1)
        self.target_state = QLabel()
        row.addWidget(self.target_state)
        sl.addLayout(row)
        self.drop = DropArea()
        self.drop.dropped.connect(self.send)
        sl.addWidget(self.drop)
        brow = QHBoxLayout()
        pick = QPushButton("📂 ファイルを選んで送る")
        pick.clicked.connect(self.pick_files)
        brow.addWidget(pick)
        opn = QPushButton("🗂 送り先のフォルダを開く")
        opn.clicked.connect(self.open_target)
        brow.addWidget(opn)
        brow.addStretch(1)
        sl.addLayout(brow)
        self.send_note = QLabel()
        self.send_note.setWordWrap(True)
        self.send_note.setStyleSheet("color: #5f6368;")
        sl.addWidget(self.send_note)
        lay.addWidget(sbox)

        # 届いたもの・送ったもの（v0.6 でタブに）
        rbox = QTabWidget()
        rtab = QWidget()
        rl = QVBoxLayout(rtab)
        rl.addWidget(QLabel("ダブルクリックで開きます（写真はながめ窓、音楽は PYAMP、DEB はいれ窓が入っていれば、そちらで開きます）"))
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self.open_item)
        rl.addWidget(self.list)
        rrow = QHBoxLayout()
        b1 = QPushButton("📄 開く")
        b1.clicked.connect(lambda: self.open_item(self.list.currentItem()))
        rrow.addWidget(b1)
        b2 = QPushButton("🗂 入っているフォルダを開く")
        b2.clicked.connect(self.open_item_folder)
        rrow.addWidget(b2)
        b3 = QPushButton("📋 別の場所にコピー")
        b3.setToolTip("届いたファイルを、同期していない場所にコピーして保管します")
        b3.clicked.connect(self.copy_out)
        rrow.addWidget(b3)
        rrow.addStretch(1)
        b4 = QPushButton("一覧を空にする")
        b4.setToolTip("一覧から消すだけで、ファイルは消しません")
        b4.clicked.connect(self.clear_list)
        rrow.addWidget(b4)
        rl.addLayout(rrow)
        rbox.addTab(rtab, "📬 届いたもの")
        stab = QWidget()
        sl2 = QVBoxLayout(stab)
        sl2.addWidget(QLabel("送ったものと、相手に届いたかの記録です（✔ が付いたら届いています）"))
        self.sent_list = QListWidget()
        sl2.addWidget(self.sent_list)
        srow = QHBoxLayout()
        srow.addStretch(1)
        sc = QPushButton("記録を空にする")
        sc.clicked.connect(self.clear_sent)
        srow.addWidget(sc)
        sl2.addLayout(srow)
        rbox.addTab(stab, "📤 送ったもの")
        lay.addWidget(rbox, 1)

        self.fill_list()
        self.fill_sent()

        self.watcher = Watcher(demo)
        self.watcher.arrived.connect(self.on_arrived)
        # 立て続けに届いたものは、まとめて1回だけ知らせる
        self.batch_timer = QTimer(self)
        self.batch_timer.setSingleShot(True)
        self.batch_timer.setInterval(4000)
        self.batch_timer.timeout.connect(self.flush_notice)

    # ── 送り先 ──
    def update_snapshot(self, s):
        first = self.snap is None
        self.snap = s
        self.check_delivered(s)
        if first:
            self.fill_sent()
        current = self.target.currentData()
        conn = {d["id"]: d["connected"] for d in s["devices"]}
        self.target.blockSignals(True)
        self.target.clear()
        best = None
        for f in s["folders"]:
            if not f["shared_ids"] or f["type"] in ("receiveonly", "receiveencrypted"):
                continue
            who = "、".join(f["shared"])
            self.target.addItem(f"{who}  ←  「{f['label']}」フォルダ", f["id"])
            if best is None and "おくりもの" in f["label"]:
                best = self.target.count() - 1
        idx = self.target.findData(current) if current else -1
        if idx < 0:
            idx = best if best is not None else 0
        self.target.setCurrentIndex(idx)
        self.target.blockSignals(False)
        f = self.current_folder()
        names = {d["id"]: d["name"] for d in s["devices"]}
        if f:
            parts = []
            for did in f["shared_ids"]:
                r = f.get("remote", {}).get(did)
                who = names.get(did, did[:7])
                if r and r["pct"] >= 100 and not r["need_items"]:
                    parts.append(f"✔ {who}：届いています")
                elif not conn.get(did):
                    left = f"（残り{r['need_items']}件）" if r and r["need_items"] else ""
                    parts.append(f"⚪ {who}：つながったら届けます{left}")
                else:
                    pct = f"{r['pct']:.0f}%" if r else ""
                    left = f"・残り{r['need_items']}件" if r and r["need_items"] else ""
                    parts.append(f"⏳ {who}：届けています {pct}{left}")
            self.target_state.setText("　".join(parts))
            self.send_note.setText(
                f"送り先の場所：{tilde(f['path'])}　— 相手のスマホでは Syncthing-Fork の同じフォルダに届きます。")
        else:
            self.target_state.setText("")
            self.send_note.setText("送り先がありません。「📋 ようす」で、相手と共有したフォルダを作ってください"
                                   "（ひな形「🎁 兄とのおくりもの」がおすすめです）。")

    def current_folder(self):
        fid = self.target.currentData()
        if not fid or not self.snap:
            return None
        for f in self.snap["folders"]:
            if f["id"] == fid:
                return f
        return None

    def pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "送るファイルを選ぶ", os.path.expanduser("~"))
        if paths:
            self.send(paths)

    def open_target(self):
        f = self.current_folder()
        if f and os.path.isdir(f["path"]):
            QDesktopServices.openUrl(QUrl.fromLocalFile(f["path"]))

    def send(self, paths):
        f = self.current_folder()
        if not f:
            QMessageBox.information(self, "かよい窓", "送り先がありません。先に相手と共有するフォルダを作ってください。")
            return
        if self.demo:
            QMessageBox.information(self, "かよい窓",
                                    f"お試しモードなので、実際には送りません。\n（{len(paths)} 件を「{f['label']}」へ）")
            return
        dest = os.path.expanduser(f["path"])
        inside = [p for p in paths if os.path.abspath(p).startswith(os.path.abspath(dest) + os.sep)]
        if inside:
            QMessageBox.information(self, "かよい窓", "そのファイルは、もう送り先のフォルダに入っています。")
            return
        self.sending_label = f["label"]
        self.sending_folder = f
        self.sending_names = [os.path.basename(p.rstrip("/")) for p in paths]
        self.win.statusBar().showMessage(f"{len(paths)} 件を「{f['label']}」に入れています…")
        self.copier.run(paths, dest)

    def copy_done(self, count, err, names=None):
        if err:
            QMessageBox.warning(self, "かよい窓", f"{count} 件まで入れたところで、うまくいきませんでした。\n{err}")
            return
        self.win.statusBar().showMessage(
            f"{count} 件を「{self.sending_label}」に入れました。相手のスマホにつながると届きます。", 8000)
        f = self.sending_folder
        self.record_sent(f, names or self.sending_names, count)
        self.win.refresh()

    def record_sent(self, f, names, count=None):
        """送ったものを記録して、届くのを見張る"""
        count = count or len(names)
        sid = f"{time.time():.6f}"
        devs = {d: "" for d in f["shared_ids"]}
        self.sent.add([{"id": sid, "time": time.strftime("%Y-%m-%d %H:%M"), "folder": f["label"],
                        "names": names[:20], "count": count, "devices": devs}])
        self.awaiting.append({"fid": f["id"], "label": f["label"], "names": list(names),
                              "count": count, "devices": set(f["shared_ids"]), "t": time.time(), "sid": sid})
        self.fill_sent()

    def check_delivered(self, s):
        """送ったものが相手に届いたら知らせる（相手がそのファイルを持っているかを直接たずねる）"""
        if not self.awaiting or self.demo:
            return
        folders = {f["id"]: f for f in s["folders"]}
        names = {d["id"]: d["name"] for d in s["devices"]}
        try:
            client = st.connect()
        except st.SyncthingError:
            return
        keep = []
        for a in self.awaiting:
            f = folders.get(a["fid"])
            if not f or time.time() - a["t"] > 2 * 86400:
                continue
            for did in list(a["devices"]):
                if all(st.has_file(client, a["fid"], n, did) for n in a["names"]):
                    a["devices"].discard(did)
                    who = names.get(did, did[:7])
                    notify(f"{who}に届きました ✔", f"「{a['label']}」に入れた {a['count']} 件")
                    self.mark_sent(a.get("sid"), did)
                    self.win.statusBar().showMessage(f"✔ {who}に届きました（「{a['label']}」の {a['count']} 件）", 10000)
            if a["devices"]:
                keep.append(a)
        self.awaiting = keep

    def folder_info(self, fid):
        if self.snap:
            for f in self.snap["folders"]:
                if f["id"] == fid:
                    return f
        return None

    def on_arrived(self, items):
        now = time.strftime("%Y-%m-%d %H:%M")
        entries = []
        for it in items:
            f = self.folder_info(it["folder"])
            label = f["label"] if f else it["folder"]
            path = os.path.join(f["path"], it["item"]) if f else ""
            sender = "、".join(f["shared"]) if f and len(f["shared"]) == 1 else ""
            if f and f["type"] == "sendonly":
                continue  # このPCから送るだけのフォルダは、届くものがない
            entries.append({"time": now, "folder": label, "name": it["item"],
                            "path": path, "sender": sender})
            if f and path and self.win.settings.folder(f["id"]).get("organize"):
                try:
                    extras.organize_photo(path)
                except OSError:
                    pass
        if not entries:
            return
        self.store.add(entries)
        self.fill_list()
        self.pending_batch.extend(entries)
        self.batch_timer.start()

    def flush_notice(self):
        batch, self.pending_batch = self.pending_batch, []
        if not batch:
            return
        senders = {e["sender"] for e in batch if e["sender"]}
        folders = {e["folder"] for e in batch}
        who = (next(iter(senders)) + "から") if len(senders) == 1 else ""
        where = f"「{next(iter(folders))}」に" if len(folders) == 1 else ""
        title = f"{who}{len(batch)}件届きました"
        names = "、".join(os.path.basename(e["name"]) for e in batch[:3])
        if len(batch) > 3:
            names += " ほか"
        notify(title, f"{where}{names}")
        self.win.statusBar().showMessage(f"📬 {title}：{names}", 10000)
        self.win.mark_new_arrivals(len(batch))

    def mark_sent(self, sid, did):
        for e in self.sent.items:
            if e.get("id") == sid:
                e["devices"][did] = time.strftime("%H:%M")
                self.sent.save()
                self.fill_sent()
                return

    def fill_sent(self):
        names = {d["id"]: d["name"] for d in (self.snap or {}).get("devices", [])}
        self.sent_list.clear()
        for e in self.sent.items:
            files = "、".join(e["names"][:3]) + (" ほか" if e["count"] > 3 else "")
            st_ = []
            for did, at in e.get("devices", {}).items():
                who = names.get(did, did[:7])
                st_.append(f"✔ {who} {at}" if at else f"⏳ {who}")
            it = QListWidgetItem(f"{e['time']}　「{e['folder']}」へ {e['count']}件（{files}）　" + "　".join(st_))
            self.sent_list.addItem(it)
        if not self.sent.items:
            it = QListWidgetItem("まだ何も送っていません。上の枠にドラッグ＆ドロップすると、ここに記録されます。")
            it.setFlags(Qt.NoItemFlags)
            self.sent_list.addItem(it)

    def clear_sent(self):
        if QMessageBox.question(self, "かよい窓", "送ったものの記録を空にしますか？（ファイルは消えません）") == QMessageBox.Yes:
            self.sent.clear()
            self.fill_sent()

    def fill_list(self):
        self.list.clear()
        for e in self.store.items:
            who = f"{e['sender']}から　" if e.get("sender") else ""
            it = QListWidgetItem(f"{e['time']}　{who}「{e['folder']}」　{e['name']}")
            it.setData(Qt.UserRole, e.get("path", ""))
            if e.get("path") and not os.path.exists(e["path"]):
                it.setForeground(Qt.gray)
                it.setToolTip("このファイルは今はありません（移動されたか消されました）")
            self.list.addItem(it)
        if not self.store.items:
            it = QListWidgetItem("まだ何も届いていません。相手から届くと、ここに並びます。")
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)

    def _path(self, item=None):
        item = item or self.list.currentItem()
        return item.data(Qt.UserRole) if item else ""

    def open_item(self, item):
        p = self._path(item)
        if p and os.path.exists(p):
            used = extras.open_with_mado(p)
            if used:
                self.win.statusBar().showMessage(f"{used}で開きました", 4000)
        elif p:
            self.win.statusBar().showMessage("そのファイルは今はありません", 4000)

    def open_item_folder(self):
        p = self._path()
        if p:
            d = os.path.dirname(p)
            if os.path.isdir(d):
                QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def copy_out(self):
        p = self._path()
        if not p or not os.path.exists(p):
            QMessageBox.information(self, "かよい窓", "コピーするファイルを一覧で選んでください。")
            return
        d = QFileDialog.getExistingDirectory(self, "コピー先を選ぶ", os.path.expanduser("~"))
        if not d:
            return
        try:
            target = unique_path(d, os.path.basename(p))
            if os.path.isdir(p):
                shutil.copytree(p, target)
            else:
                shutil.copy2(p, target)
        except OSError as e:
            QMessageBox.warning(self, "かよい窓", f"コピーできませんでした。\n{e}")
            return
        self.win.statusBar().showMessage(f"{target} にコピーしました", 6000)

    def clear_list(self):
        if QMessageBox.question(self, "かよい窓", "一覧を空にしますか？（ファイルそのものは消えません）") == QMessageBox.Yes:
            self.store.clear()
            self.fill_list()
