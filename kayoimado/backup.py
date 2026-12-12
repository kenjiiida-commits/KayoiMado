"""設定の保存と復元（v0.7）

Ubuntu を入れ直したあとでも、スマホを登録し直さなくてすむように、
Syncthing の設定と「このパソコンの身分証（鍵）」、かよい窓の設定を 1 つの zip にまとめる。

  書き出し：kayoimado --export [保存先]
  復元　　：kayoimado --import ファイル.zip
（よみがえり窓などのほかのソフトからも呼べるように、コマンドでも使える）
"""
import json
import os
import shutil
import subprocess
import time
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFileDialog, QMessageBox,
)

from . import syncthing as st
from . import extras
from .exchange import DATA_DIR

ST_FILES = ["config.xml", "cert.pem", "key.pem", "https-cert.pem", "https-key.pem"]
MUST = {"config.xml", "cert.pem", "key.pem"}
KAYOI_FILES = {   # zip の中の名前 → パソコンの場所
    "kayoimado/settings.json": extras.SETTINGS_FILE,
    "kayoimado/received.json": os.path.join(DATA_DIR, "received.json"),
    "kayoimado/sent.json": os.path.join(DATA_DIR, "sent.json"),
}
DEFAULT_ST_DIR = os.path.expanduser("~/.local/state/syncthing")


class BackupError(Exception):
    pass


def default_name():
    return os.path.join(os.path.expanduser("~"), f"かよい窓の設定_{datetime.now():%Y%m%d}.zip")


def st_dir():
    cfg = st.find_config()
    return os.path.dirname(cfg) if cfg else None


def export_backup(path=None):
    """設定を zip に書き出して、そのパスを返す"""
    src = st_dir()
    if not src:
        raise BackupError("Syncthing の設定が見つかりません。まだ一度も起動していないかもしれません。")
    if not path:
        path = default_name()
    elif os.path.isdir(path):
        path = os.path.join(path, os.path.basename(default_name()))
    info = {"app": "kayoimado", "made": datetime.now().isoformat(timespec="seconds"),
            "host": os.uname().nodename, "syncthing_dir": src}
    try:
        info["folders"] = folder_paths(os.path.join(src, "config.xml"))
    except (OSError, ET.ParseError):
        info["folders"] = []
    old = os.umask(0o077)   # 鍵が入るので、自分だけが読めるように
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name in ST_FILES:
                f = os.path.join(src, name)
                if os.path.isfile(f):
                    z.write(f, "syncthing/" + name)
            for arc, f in KAYOI_FILES.items():
                if os.path.isfile(f):
                    z.write(f, arc)
            z.writestr("kayoimado-backup.json", json.dumps(info, ensure_ascii=False, indent=1))
    finally:
        os.umask(old)
    os.chmod(path, 0o600)
    return path


def folder_paths(config_xml):
    """config.xml から (名前, 場所) の一覧を取り出す"""
    root = ET.parse(config_xml).getroot()
    out = []
    for f in root.findall("folder"):
        p = os.path.expanduser(f.get("path", ""))
        out.append((f.get("label") or f.get("id", ""), p))
    return out


def read_info(path):
    """zip の中身を確かめて、案内用の情報を返す"""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            info = {}
            if "kayoimado-backup.json" in names:
                info = json.loads(z.read("kayoimado-backup.json").decode("utf-8"))
    except (OSError, zipfile.BadZipFile, ValueError) as e:
        raise BackupError(f"このファイルは読めません：{e}")
    lacks = [n for n in MUST if "syncthing/" + n not in names]
    if lacks:
        raise BackupError("かよい窓の設定ファイルではないようです（" + "、".join(lacks) + " がありません）。")
    return info


def stop_syncthing():
    """Syncthing を止める（設定ファイルを入れ替えるため）"""
    try:
        subprocess.run(["systemctl", "--user", "stop", "syncthing.service"],
                       capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:   # systemd 以外で動いているときは、API で止める
        c = st.connect()
        c.request("POST", "/rest/system/shutdown")
    except Exception:
        pass
    for _ in range(20):
        try:
            st.connect().request("GET", "/rest/system/ping")
        except Exception:
            return
        time.sleep(0.5)


def import_backup(path, start=True):
    """zip から設定を戻す。(メッセージの行のリスト) を返す"""
    read_info(path)
    dest = st_dir() or DEFAULT_ST_DIR
    os.makedirs(dest, exist_ok=True)
    stop_syncthing()
    lines = []
    # 念のため、今の設定を残しておく
    keep = os.path.join(dest, f"kayoimado-before-restore-{datetime.now():%Y%m%d-%H%M%S}")
    saved = False
    for name in ST_FILES:
        f = os.path.join(dest, name)
        if os.path.isfile(f):
            os.makedirs(keep, mode=0o700, exist_ok=True)
            shutil.copy2(f, keep)
            saved = True
    if saved:
        lines.append(f"今までの設定は {extras_tilde(keep)} に残しました。")
    with zipfile.ZipFile(path) as z:
        for name in ST_FILES:
            arc = "syncthing/" + name
            if arc in z.namelist():
                target = os.path.join(dest, name)
                with z.open(arc) as r, open(target, "wb") as w:
                    shutil.copyfileobj(r, w)
                os.chmod(target, 0o600)
        for arc, target in KAYOI_FILES.items():
            if arc in z.namelist():
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(arc) as r, open(target, "wb") as w:
                    shutil.copyfileobj(r, w)
    lines.append("このパソコンの身分証（鍵）と、機器・フォルダの登録を戻しました。")
    # フォルダの場所がなければ作る（.stfolder は Syncthing の「ここが同期フォルダ」の目印）
    made = []
    for label, p in folder_paths(os.path.join(dest, "config.xml")):
        if p and not os.path.isdir(p):
            try:
                os.makedirs(os.path.join(p, ".stfolder"), exist_ok=True)
                made.append(label)
            except OSError:
                lines.append(f"⚠ 「{label}」の場所 {p} を作れませんでした。")
        elif p and not os.path.exists(os.path.join(p, ".stfolder")):
            try:
                os.makedirs(os.path.join(p, ".stfolder"), exist_ok=True)
            except OSError:
                pass
    if made:
        lines.append("空のフォルダを作りました：" + "、".join(made)
                     + "。スマホとつながると、中身が届きます。")
    if start:
        ok, msg = st.start_syncthing()
        lines.append(msg)
    return lines


def extras_tilde(p):
    home = os.path.expanduser("~")
    return "~" + p[len(home):] if p.startswith(home) else p


class BackupDialog(QDialog):
    def __init__(self, window, demo=False):
        super().__init__(window)
        self.win, self.demo = window, demo
        self.setWindowTitle("設定の保存と復元")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        t = QLabel(
            "Ubuntu を入れ直す前に、かよい窓の設定を<b>1 つのファイル</b>に保存しておくと、"
            "入れ直したあと［ファイルから戻す］を押すだけで、スマホを登録し直さずに元どおり同期できます。"
            "<br><br>保存されるもの：このパソコンの身分証（鍵）、登録した機器とフォルダ、"
            "かよい窓の設定（おまかせ・送ったもの・届いたもの）。<br>"
            "<b>ファイルの中身（写真など）は入りません。</b>中身はスマホから届き直します。")
        t.setWordWrap(True)
        lay.addWidget(t)
        warn = QLabel("⚠ このファイルには鍵が入っています。人に渡したり、ネットに上げたりしないでください。"
                      "USB メモリや外付け HDD など、パソコンの外にも置いておくと安心です。")
        warn.setWordWrap(True)
        warn.setStyleSheet("color: #b3261e;")
        lay.addWidget(warn)
        row = QHBoxLayout()
        b1 = QPushButton("💾 ファイルに保存する")
        b1.clicked.connect(self.do_export)
        b2 = QPushButton("↩ ファイルから戻す")
        b2.clicked.connect(self.do_import)
        row.addWidget(b1)
        row.addWidget(b2)
        lay.addLayout(row)
        tip = QLabel("よみがえり窓などのほかのソフトからは、端末で "
                     "<code>kayoimado --export</code> ／ <code>kayoimado --import ファイル.zip</code> "
                     "でも使えます。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #5f6368;")
        lay.addWidget(tip)
        close = QPushButton("閉じる")
        close.clicked.connect(self.close)
        lay.addWidget(close)

    def do_export(self):
        if self.demo:
            QMessageBox.information(self, "かよい窓", "お試しモードでは保存しません。")
            return
        path, _ = QFileDialog.getSaveFileName(self, "設定の保存先", default_name(), "zip (*.zip)")
        if not path:
            return
        if not path.endswith(".zip"):
            path += ".zip"
        try:
            path = export_backup(path)
        except (BackupError, OSError) as e:
            QMessageBox.warning(self, "かよい窓", str(e))
            return
        QMessageBox.information(self, "かよい窓", f"保存しました：\n{path}")

    def do_import(self):
        if self.demo:
            QMessageBox.information(self, "かよい窓", "お試しモードでは戻しません。")
            return
        path, _ = QFileDialog.getOpenFileName(self, "戻す設定ファイル", os.path.expanduser("~"), "zip (*.zip)")
        if not path:
            return
        try:
            info = read_info(path)
        except BackupError as e:
            QMessageBox.warning(self, "かよい窓", str(e))
            return
        folders = "\n".join(f"・{a}" for a, _ in info.get("folders", [])) or "（記録なし）"
        ok = QMessageBox.question(
            self, "かよい窓",
            f"{info.get('made', '?')} に「{info.get('host', '?')}」で保存した設定に戻します。\n\n"
            f"フォルダ：\n{folders}\n\n"
            "今の Syncthing の設定は入れ替わります（念のため、今の設定も残しておきます）。続けますか？")
        if ok != QMessageBox.Yes:
            return
        try:
            lines = import_backup(path)
        except (BackupError, OSError) as e:
            QMessageBox.warning(self, "かよい窓", str(e))
            return
        if hasattr(self.win, "settings"):
            try:
                self.win.settings = extras.Settings()
            except Exception:
                pass
        QMessageBox.information(self, "かよい窓", "\n".join(lines))
        if hasattr(self.win, "refresh"):
            self.win.refresh()


def cli(argv):
    """--export / --import をコマンドで使う。終わったら終了コードを返す（該当なしは None）"""
    try:
        if "--export" in argv:
            i = argv.index("--export")
            dest = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else None
            print(export_backup(dest))
            return 0
        if "--import" in argv:
            i = argv.index("--import")
            if i + 1 >= len(argv):
                print("使い方：kayoimado --import ファイル.zip")
                return 2
            for line in import_backup(argv[i + 1]):
                print(line)
            return 0
    except (BackupError, OSError) as e:
        print(f"エラー：{e}")
        return 1
    return None
