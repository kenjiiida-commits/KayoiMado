"""かよい窓 v0.5「安心機能」

- ゴミ箱から戻す：Syncthing のゴミ箱（フォルダの中の .stversions）に残った
  ファイルを一覧にして、元の場所に戻す
- 食い違い：PC とスマホの両方で同じファイルを変えたときにできる
  「〜.sync-conflict-日付-時刻-機器.拡張子」を見つけて、どちらを残すか選ぶ
  （選ばなかったほうはデスクトップのゴミ箱へ。すぐには消さない）
"""
import os
import re
import shutil
import threading
import time

from PySide6.QtCore import Qt, QObject, Signal, QUrl, QFile
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QTreeWidget, QTreeWidgetItem, QMessageBox, QHeaderView, QAbstractItemView,
)

from .dialogs import tilde

VERSION_TAG = re.compile(r"~\d{8}-\d{6}(?=\.[^./]*$|$)")
CONFLICT_TAG = re.compile(r"\.sync-conflict-\d{8}-\d{6}-[A-Z0-9]{7}")
SKIP_DIRS = {".stversions", ".stfolder", ".stfolder.removed-"}


def human_bytes(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def when(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def move_to_trash(path):
    f = QFile(path)
    if f.moveToTrash():
        return True
    return False


def unique(path, suffix):
    base, ext = os.path.splitext(path)
    p = f"{base}{suffix}{ext}"
    n = 2
    while os.path.exists(p):
        p = f"{base}{suffix}{n}{ext}"
        n += 1
    return p


# ───────── ゴミ箱から戻す ─────────

def list_versions(folder_path):
    """.stversions の中のファイル：[(元の相対パス, 実際のパス, 時刻, 大きさ)]"""
    root = os.path.join(folder_path, ".stversions")
    out = []
    if not os.path.isdir(root):
        return out
    for d, _dirs, files in os.walk(root):
        for name in files:
            p = os.path.join(d, name)
            rel = os.path.relpath(p, root)
            orig = VERSION_TAG.sub("", rel)
            try:
                stt = os.stat(p)
            except OSError:
                continue
            out.append((orig, p, stt.st_mtime, stt.st_size))
    out.sort(key=lambda x: x[2], reverse=True)
    return out


class RestoreDialog(QDialog):
    def __init__(self, parent, folders, row=-1):
        super().__init__(parent)
        self.setWindowTitle("🛟 消したファイルを戻す")
        self.resize(760, 480)
        self.folders = [f for f in folders if os.path.isdir(f["path"])]
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("ゴミ箱をオンにしたフォルダでは、消したり上書きしたりしたファイルが30日間とってあります。"
                             "<br>戻したいファイルを選んで［↩ 元の場所に戻す］を押してください。"))
        row_l = QHBoxLayout()
        row_l.addWidget(QLabel("フォルダ："))
        self.combo = QComboBox()
        for f in self.folders:
            mark = "" if f["versioning"] else "（ゴミ箱オフ）"
            self.combo.addItem(f"「{f['label']}」{mark}", f["path"])
        row_l.addWidget(self.combo, 1)
        lay.addLayout(row_l)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["ファイル", "ゴミ箱に入った時刻", "大きさ"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        lay.addWidget(self.tree, 1)
        self.empty = QLabel()
        self.empty.setStyleSheet("color: #5f6368;")
        lay.addWidget(self.empty)
        brow = QHBoxLayout()
        b1 = QPushButton("↩ 元の場所に戻す")
        b1.clicked.connect(self.restore)
        brow.addWidget(b1)
        b2 = QPushButton("📂 ゴミ箱フォルダを開く")
        b2.clicked.connect(self.open_dir)
        brow.addWidget(b2)
        brow.addStretch(1)
        close = QPushButton("閉じる")
        close.clicked.connect(self.accept)
        brow.addWidget(close)
        lay.addLayout(brow)
        self.combo.currentIndexChanged.connect(self.fill)
        # 一覧で選んでいたフォルダを最初に出す
        if 0 <= row < len(folders):
            idx = self.combo.findData(folders[row]["path"])
            if idx >= 0:
                self.combo.setCurrentIndex(idx)
        self.fill()

    def folder_path(self):
        return self.combo.currentData() or ""

    def fill(self):
        self.tree.clear()
        items = list_versions(self.folder_path()) if self.folder_path() else []
        for orig, real, ts, size in items:
            it = QTreeWidgetItem([orig, when(ts), human_bytes(size)])
            it.setData(0, Qt.UserRole, (orig, real))
            self.tree.addTopLevelItem(it)
        if not self.folders:
            self.empty.setText("同期しているフォルダがありません。")
        elif not items:
            self.empty.setText("このフォルダのゴミ箱は空です。"
                               "（ゴミ箱がオフのフォルダは「⚙ 設定を変える」でオンにできます）")
        else:
            self.empty.setText(f"{len(items)} 件あります。")

    def restore(self):
        sel = self.tree.selectedItems()
        if not sel:
            QMessageBox.information(self, "かよい窓", "戻すファイルを選んでください。")
            return
        base = self.folder_path()
        done = 0
        for it in sel:
            orig, real = it.data(0, Qt.UserRole)
            dest = os.path.join(base, orig)
            if os.path.exists(dest):
                ans = QMessageBox.question(
                    self, "同じ名前があります",
                    f"「{orig}」は今もあります。\n\n［はい］今あるものと入れ替える（今あるものはゴミ箱へ）\n"
                    "［いいえ］「〜（戻したもの）」という名前で戻す",
                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
                if ans == QMessageBox.Cancel:
                    break
                if ans == QMessageBox.Yes:
                    if not move_to_trash(dest):
                        os.replace(dest, unique(dest, "（入れ替え前）"))
                else:
                    dest = unique(dest, "（戻したもの）")
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(real, dest)
                done += 1
            except OSError as e:
                QMessageBox.warning(self, "かよい窓", f"「{orig}」を戻せませんでした。\n{e}")
        if done:
            QMessageBox.information(self, "かよい窓", f"{done} 件を元の場所に戻しました。")
        self.fill()

    def open_dir(self):
        p = os.path.join(self.folder_path(), ".stversions")
        if os.path.isdir(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))
        else:
            QMessageBox.information(self, "かよい窓", "このフォルダのゴミ箱はまだありません。")


# ───────── 食い違い ─────────

def find_conflicts(paths, limit=500):
    """[(食い違い版のパス, 元のパス)]"""
    out = []
    for root in paths:
        if not root or not os.path.isdir(root):
            continue
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".stfolder")]
            for name in files:
                if ".sync-conflict-" in name:
                    p = os.path.join(d, name)
                    out.append((p, os.path.join(d, CONFLICT_TAG.sub("", name))))
                    if len(out) >= limit:
                        return out
    return out


class ConflictScanner(QObject):
    """裏で食い違いを数える（大きなフォルダでも画面を止めない）"""
    counted = Signal(int)

    def __init__(self):
        super().__init__()
        self.busy = False

    def scan(self, paths):
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                self.counted.emit(len(find_conflicts(paths)))
            finally:
                self.busy = False
        threading.Thread(target=work, daemon=True).start()


class ConflictDialog(QDialog):
    def __init__(self, parent, folders):
        super().__init__(parent)
        self.setWindowTitle("⚠ 食い違い")
        self.resize(820, 460)
        self.folders = folders
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(
            "PC とスマホの両方で同じファイルを変えると、片方が「食い違い版」として残ります。"
            "<br>どちらを残すか選んでください。選ばなかったほうは<b>デスクトップのゴミ箱</b>に入るので、あとから戻せます。"))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["フォルダ", "ファイル", "元のほう", "食い違い版"])
        self.tree.setRootIsDecorated(False)
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        lay.addWidget(self.tree, 1)
        self.empty = QLabel()
        self.empty.setStyleSheet("color: #5f6368;")
        lay.addWidget(self.empty)
        brow = QHBoxLayout()
        b0 = QPushButton("👀 両方開いて見比べる")
        b0.clicked.connect(self.open_both)
        brow.addWidget(b0)
        b1 = QPushButton("元のほうを残す")
        b1.clicked.connect(lambda: self.resolve(keep_conflict=False))
        brow.addWidget(b1)
        b2 = QPushButton("食い違い版を残す")
        b2.clicked.connect(lambda: self.resolve(keep_conflict=True))
        brow.addWidget(b2)
        brow.addStretch(1)
        close = QPushButton("閉じる")
        close.clicked.connect(self.accept)
        brow.addWidget(close)
        lay.addLayout(brow)
        self.fill()

    def label_for(self, path):
        best = None
        for f in self.folders:
            if path.startswith(f["path"].rstrip("/") + "/"):
                if best is None or len(f["path"]) > len(best["path"]):
                    best = f
        return best

    def fill(self):
        self.tree.clear()
        items = find_conflicts([f["path"] for f in self.folders])
        for conflict, orig in items:
            f = self.label_for(conflict)
            rel = os.path.relpath(orig, f["path"]) if f else orig

            def info(p):
                try:
                    stt = os.stat(p)
                    return f"{when(stt.st_mtime)}（{human_bytes(stt.st_size)}）"
                except OSError:
                    return "（ありません）"
            it = QTreeWidgetItem([f["label"] if f else "", rel, info(orig), info(conflict)])
            it.setData(0, Qt.UserRole, (conflict, orig))
            self.tree.addTopLevelItem(it)
        self.empty.setText("食い違いはありません。安心してください。" if not items
                           else f"{len(items)} 件あります。新しい時刻のほうが、あとから変えたものです。")

    def current(self):
        it = self.tree.currentItem()
        if not it:
            QMessageBox.information(self, "かよい窓", "一覧からファイルを選んでください。")
            return None
        return it.data(0, Qt.UserRole)

    def open_both(self):
        c = self.current()
        if c:
            for p in c:
                if os.path.exists(p):
                    QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def resolve(self, keep_conflict):
        c = self.current()
        if not c:
            return
        conflict, orig = c
        try:
            if keep_conflict:
                if os.path.exists(orig) and not move_to_trash(orig):
                    os.replace(orig, unique(orig, "（前のもの）"))
                os.replace(conflict, orig)
            else:
                if not move_to_trash(conflict):
                    QMessageBox.warning(self, "かよい窓", "ゴミ箱に入れられませんでした。")
                    return
        except OSError as e:
            QMessageBox.warning(self, "かよい窓", f"うまくいきませんでした。\n{e}")
            return
        self.fill()
