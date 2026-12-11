"""かよい窓 v0.6：毎日の使い勝手と窓シリーズ連携

- 設定の保存（フォルダごとの「片付け」「写真の整理」「見張るファイル」）
- 古いファイルの片付け（新しい順に N 件だけ残す。古いものはデスクトップのゴミ箱へ）
- 届いた写真を月ごとのフォルダにコピーして整理
- 見張るファイル（そだて窓で作った APK など）が新しくなったら、配布フォルダに入れる
- 空き容量の見張り
- 窓シリーズ（ながめ窓・PYAMP・いれ窓）で開く
- 外出先・電池の設定の案内
"""
import json
import os
import shutil
import subprocess
import time

from PySide6.QtCore import QFile, QStandardPaths, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QRadioButton, QButtonGroup, QGroupBox,
    QDialogButtonBox, QMessageBox,
)

from . import syncthing as st

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "kayoimado")
SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff"}
AUDIO_EXTS = {".mp3", ".flac", ".ogg", ".oga", ".m4a", ".aac", ".wav", ".opus", ".wma"}
LOW_FREE_BYTES = 5 * 1024 ** 3      # 5 GB
LOW_FREE_RATIO = 0.05               # 5%


# ───────── 設定 ─────────

class Settings:
    def __init__(self, path=SETTINGS_FILE):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("folders", {})

    def folder(self, fid):
        return dict(self.data["folders"].get(fid, {}))

    def set_folder(self, fid, values):
        clean = {k: v for k, v in values.items() if v not in (None, "", 0, False)}
        if clean:
            self.data["folders"][fid] = clean
        else:
            self.data["folders"].pop(fid, None)
        self.save()

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass


def move_to_trash(path):
    return QFile(path).moveToTrash()


# ───────── 片付け ─────────

def cleanup_folder(path, keep):
    """フォルダのすぐ下のファイルを、拡張子ごとに新しい順で keep 件だけ残す。
    古いものはデスクトップのゴミ箱へ。片付けた件数を返す"""
    if keep <= 0 or not os.path.isdir(path):
        return 0
    groups = {}
    for name in os.listdir(path):
        if name.startswith(".") or name.startswith("~syncthing~") or ".sync-conflict-" in name:
            continue
        p = os.path.join(path, name)
        if not os.path.isfile(p):
            continue
        ext = os.path.splitext(name)[1].lower()
        groups.setdefault(ext, []).append((os.path.getmtime(p), p))
    removed = 0
    for files in groups.values():
        files.sort(reverse=True)
        for _, p in files[keep:]:
            if move_to_trash(p):
                removed += 1
    return removed


# ───────── 写真の整理 ─────────

def pictures_root():
    base = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation) or os.path.expanduser("~/Pictures")
    return os.path.join(base, "かよい窓")


def organize_photo(path):
    """届いた写真を「ピクチャ/かよい窓/2026年12月/」にコピーする（元はそのまま）"""
    if os.path.splitext(path)[1].lower() not in IMAGE_EXTS or not os.path.isfile(path):
        return None
    t = time.localtime(os.path.getmtime(path))
    dest_dir = os.path.join(pictures_root(), f"{t.tm_year}年{t.tm_mon:02d}月")
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(path))
    if os.path.exists(dest) and os.path.getsize(dest) == os.path.getsize(path):
        return dest   # もう整理済み
    base, ext = os.path.splitext(dest)
    n = 2
    while os.path.exists(dest):
        dest = f"{base} ({n}){ext}"
        n += 1
    shutil.copy2(path, dest)
    return dest


# ───────── 見張るファイル（APK など） ─────────

def check_watch(src, folder_path, last_mtime):
    """src が last_mtime より新しくなっていたら、日時付きの名前で folder_path にコピー。
    戻り値：(新しい mtime, コピー先 or None)"""
    if not src or not os.path.isfile(src) or not os.path.isdir(folder_path):
        return last_mtime, None
    m = os.path.getmtime(src)
    if last_mtime and m <= last_mtime:
        return last_mtime, None
    if not last_mtime:
        return m, None   # 初めて見たときは、今の版を「基準」にするだけ
    # 書き込み途中を避けるため、数秒変化がないことを確かめる
    if time.time() - m < 5:
        return last_mtime, None
    stem, ext = os.path.splitext(os.path.basename(src))
    dest = os.path.join(folder_path, f"{stem}_{time.strftime('%Y%m%d-%H%M', time.localtime(m))}{ext}")
    shutil.copy2(src, dest)
    return m, dest


# ───────── 空き容量 ─────────

def free_space(path=None):
    path = path or os.path.expanduser("~")
    while path and not os.path.exists(path):
        path = os.path.dirname(path)
    u = shutil.disk_usage(path)
    return u.free, u.total


def is_low(free, total):
    return free < LOW_FREE_BYTES or (total and free / total < LOW_FREE_RATIO)


# ───────── 窓シリーズで開く ─────────

def mado_app_for(path):
    """拡張子に合う窓シリーズのアプリ（入っていれば）：(コマンド, 名前)"""
    ext = os.path.splitext(path)[1].lower()
    if ext in IMAGE_EXTS and shutil.which("nagamemado"):
        return "nagamemado", "ながめ窓"
    if ext in AUDIO_EXTS and shutil.which("pyamp"):
        return "pyamp", "PYAMP"
    if ext == ".deb" and shutil.which("iremado"):
        return "iremado", "いれ窓"
    return None, None


def open_with_mado(path):
    """窓シリーズで開ければ開き、なければふつうに開く。使ったアプリ名を返す"""
    cmd, name = mado_app_for(path)
    if cmd:
        try:
            subprocess.Popen([cmd, path], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return name
        except OSError:
            pass
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    return None


# ───────── 外出先・電池の設定 ─────────

class AwayDialog(QDialog):
    def __init__(self, parent, demo=False):
        super().__init__(parent)
        self.demo = demo
        self.setWindowTitle("🌍 外出先と電池の設定")
        self.setMinimumSize(680, 470)
        lay = QVBoxLayout(self)

        box = QGroupBox("パソコン側：家の外にいるスマホとも同期しますか？")
        bl = QVBoxLayout(box)
        self.home_only = QRadioButton("🏠 家の中だけ（同じ Wi-Fi のときだけ同期する）")
        self.anywhere = QRadioButton("🌍 外出先でも（スマホがモバイル回線でも同期する）")
        g = QButtonGroup(self)
        g.addButton(self.home_only)
        g.addButton(self.anywhere)
        bl.addWidget(self.home_only)
        bl.addWidget(self.anywhere)
        note = QLabel(
            "「外出先でも」にすると、Syncthing の中継サーバーを通ってつながります。"
            "中身は最初から暗号化されているので、中継サーバーにも中は見えません。"
            "<br>「家の中だけ」にすると、外へは一切出ません（事務所モードの考え方と同じです）。")
        note.setWordWrap(True)
        note.setStyleSheet("color: #5f6368;")
        bl.addWidget(note)
        lay.addWidget(box)

        phone = QGroupBox("スマホ側：通信量と電池を守る設定（Syncthing-Fork）")
        pl = QVBoxLayout(phone)
        tips = QLabel(
            "Syncthing-Fork の<b>設定 → 動作条件（Run conditions）</b>で、次のように選べます。"
            "<ul>"
            "<li><b>Wi-Fi のときだけ動かす</b>：モバイル回線の通信量を使いません（おすすめ）</li>"
            "<li><b>充電中だけ動かす</b>：電池を減らしたくないとき。夜に充電しながら同期します</li>"
            "<li><b>決まった Wi-Fi だけ</b>：家の Wi-Fi の名前を選んでおくと、外の Wi-Fi では動きません</li>"
            "</ul>"
            "お兄さんのスマホには「Wi-Fi のときだけ」をおすすめします。"
            "<br>（Syncthing-Fork の版によって、項目の名前が少し違うことがあります）")
        tips.setWordWrap(True)
        pl.addWidget(tips)
        lay.addWidget(phone)

        bb = QDialogButtonBox()
        bb.addButton("保存する", QDialogButtonBox.AcceptRole)
        bb.addButton("閉じる", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.load()

    def load(self):
        anywhere = True
        if not self.demo:
            try:
                o = st.connect().get("/rest/config/options")
                anywhere = bool(o.get("globalAnnounceEnabled", True) or o.get("relaysEnabled", True))
            except st.SyncthingError:
                pass
        (self.anywhere if anywhere else self.home_only).setChecked(True)

    def save(self):
        if self.demo:
            QMessageBox.information(self, "かよい窓", "お試しモードなので、実際には変更しません。")
            self.accept()
            return
        on = self.anywhere.isChecked()
        try:
            st.connect().request("PATCH", "/rest/config/options", {
                "globalAnnounceEnabled": on, "relaysEnabled": on, "natEnabled": on,
                "localAnnounceEnabled": True,
            })
        except st.SyncthingError as e:
            QMessageBox.warning(self, "かよい窓", f"保存できませんでした。\n{e}")
            return
        QMessageBox.information(self, "かよい窓",
                                "外出先でも同期するようにしました。" if on else "家の中だけで同期するようにしました。")
        self.accept()
