"""かよい窓 v0.2 の小さな画面（ダイアログ）たち"""
import os

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QPixmap, QPainter, QColor, QFont
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel, QLineEdit,
    QPushButton, QRadioButton, QButtonGroup, QCheckBox, QDialogButtonBox,
    QFileDialog, QGroupBox, QListWidget, QListWidgetItem, QSpinBox,
)

from . import syncthing as st

DIRECTIONS = [
    ("sendreceive", "⇄ 両方向", "どちらで変えても、両方を同じにそろえます（勉強資料など）"),
    ("receiveonly", "← このPCは受け取るだけ", "スマホから届いたものをPCに集めます（スマホの写真など）"),
    ("sendonly", "→ このPCから送るだけ", "PCのものをスマホに配ります（音楽、DEB・APKなど）"),
]

# フォルダのひな形（名前, 置き場所, 向き, 説明）
TEMPLATES = [
    ("📷 スマホの写真", "スマホの写真", None, "receiveonly",
     "スマホで撮った写真を PC に集めます。スマホ側では「カメラ」フォルダを共有してください。"),
    ("📚 勉強資料", "勉強資料", None, "sendreceive",
     "PDF やメモを PC とスマホの両方で使います。"),
    ("🎵 音楽（PYAMP）", "音楽", "~/Music", "sendonly",
     "PC の音楽をスマホに配ります。"),
    ("📦 DEB・APK", "DEB・APK", None, "sendonly",
     "PC で作ったアプリ（DEB・APK）をスマホに届けます。"),
    ("🎁 兄とのおくりもの", "兄とのおくりもの", None, "sendreceive",
     "ここに置いたファイルが、お兄さんのスマホにも届きます。"),
    ("📚 司法書士クエスト配布", "司法書士クエスト", None, "sendonly",
     "新しい APK や週刊司法書士ニュースのデータをここに置くと、登録したスマホ全部に届きます。"
     "スマホでは Syncthing-Fork で「内部ストレージ/司法書士クエスト」などに保存すると、アプリから読み込みやすくなります。",
     True),
    ("📁 自由に作る", "", None, "sendreceive", "名前と場所を自分で決めます。"),
]


class DirectionPicker(QGroupBox):
    changed = Signal()

    def __init__(self, current="sendreceive"):
        super().__init__("同期の向き")
        lay = QVBoxLayout(self)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key, title, desc in DIRECTIONS:
            b = QRadioButton(f"{title}　—　{desc}")
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        self.set(current)
        self.group.buttonClicked.connect(lambda _b: self.changed.emit())

    def set(self, key):
        (self.buttons.get(key) or self.buttons["sendreceive"]).setChecked(True)

    def value(self):
        for key, b in self.buttons.items():
            if b.isChecked():
                return key
        return "sendreceive"


class DevicePicker(QGroupBox):
    def __init__(self, devices, checked_ids=()):
        super().__init__("共有する相手")
        lay = QVBoxLayout(self)
        self.boxes = {}
        if not devices:
            lay.addWidget(QLabel("まだ機器が登録されていません。"))
        for d in devices:
            cb = QCheckBox(d["name"])
            cb.setChecked(d["id"] in checked_ids)
            self.boxes[d["id"]] = cb
            lay.addWidget(cb)

    def value(self):
        return [i for i, cb in self.boxes.items() if cb.isChecked()]


class PathPicker(QHBoxLayout):
    def __init__(self, path):
        super().__init__()
        self.edit = QLineEdit(path)
        self.addWidget(self.edit, 1)
        b = QPushButton("📂 選ぶ…")
        b.clicked.connect(self.choose)
        self.addWidget(b)

    def choose(self):
        start = os.path.expanduser(self.edit.text()) or os.path.expanduser("~")
        while start and not os.path.isdir(start):
            start = os.path.dirname(start)
        d = QFileDialog.getExistingDirectory(None, "置き場所を選ぶ", start)
        if d:
            self.edit.setText(d)

    def value(self):
        return self.edit.text().strip()


class PathFilePicker(QHBoxLayout):
    """ファイルを1つ選ぶ欄（空ならなし）"""

    def __init__(self, path):
        super().__init__()
        self.edit = QLineEdit(path)
        self.edit.setPlaceholderText("（なし）例：~/development/shiho_quest/build/app/outputs/flutter-apk/app-release.apk")
        self.addWidget(self.edit, 1)
        b = QPushButton("📄 選ぶ…")
        b.clicked.connect(self.choose)
        self.addWidget(b)
        c = QPushButton("消す")
        c.clicked.connect(lambda: self.edit.setText(""))
        self.addWidget(c)

    def choose(self):
        start = os.path.expanduser("~/development")
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        f, _ = QFileDialog.getOpenFileName(None, "見張るファイルを選ぶ", start)
        if f:
            self.edit.setText(f)

    def value(self):
        return os.path.expanduser(self.edit.text().strip())


def trash_box(checked=True):
    cb = QCheckBox("🗑 ゴミ箱を使う（消したり上書きしたりしたファイルを30日間とっておく）")
    cb.setChecked(checked)
    return cb


def keep_box(checked=False):
    cb = QCheckBox("🛡 相手が消しても、このPCには残す（スマホの容量を空けるために消すとき）")
    cb.setToolTip("Syncthing の「Ignore Delete」です。スマホで写真を消しても、パソコンの写真は消えません。\n"
                  "「このPCから送るだけ」のフォルダでは働きません。")
    cb.setChecked(checked)
    return cb


def tilde(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home) else path


class AcceptFolderDialog(QDialog):
    """スマホから届いたフォルダの誘いを受け入れる"""

    def __init__(self, parent, label, device_name, hint=None):
        super().__init__(parent)
        self.setWindowTitle("フォルダの誘いを受け入れる")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{device_name}</b> から「<b>{label}</b>」フォルダの共有の誘いが届いています。"
                             "<br>PC のどこに置くかと、同期の向きを決めてください。"))
        form = QFormLayout()
        self.name = QLineEdit(label)
        form.addRow("名前", self.name)
        self.path = PathPicker(tilde(st.default_folder_path(label)))
        self.name.textEdited.connect(lambda t: self.path.edit.setText(tilde(st.default_folder_path(t))))
        form.addRow("PC での置き場所", self.path)
        lay.addLayout(form)
        guess = "receiveonly" if any(w in label.lower() for w in ("camera", "dcim", "カメラ", "写真")) else "sendreceive"
        self.direction = DirectionPicker(hint or guess)
        lay.addWidget(self.direction)
        if hint:
            note = QLabel("✔ 相手のかよい窓に合わせて、向きを選んでおきました。")
            note.setStyleSheet("color: #2e7d32;")
            lay.addWidget(note)
        self.trash = trash_box()
        lay.addWidget(self.trash)
        photo = any(w in label.lower() for w in ("camera", "dcim", "カメラ", "写真"))
        self.keep = keep_box(hint == "receiveonly" or photo)
        lay.addWidget(self.keep)
        self.direction.changed.connect(lambda: self.keep.setEnabled(self.direction.value() != "sendonly"))
        self.keep.setEnabled(self.direction.value() != "sendonly")
        bb = QDialogButtonBox()
        bb.addButton("受け入れる", QDialogButtonBox.AcceptRole)
        bb.addButton("やめる", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self):
        return self.name.text().strip(), self.path.value(), self.direction.value(), self.trash.isChecked()

    def keep_deleted(self):
        return self.keep.isChecked() and self.direction.value() != "sendonly"


class FolderSettingsDialog(QDialog):
    """フォルダの向き・共有相手・ゴミ箱を変える"""

    def __init__(self, parent, folder, devices, extra=None):
        super().__init__(parent)
        extra = extra or {}
        self.setWindowTitle(f"「{folder['label']}」の設定")
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(folder["label"])
        form.addRow("名前", self.name)
        form.addRow("場所", QLabel(tilde(folder["path"])))
        lay.addLayout(form)
        note = QLabel("名前を変えても、PC のフォルダの場所やスマホ側の名前は変わりません（かよい窓での呼び名です）。")
        note.setWordWrap(True)
        note.setStyleSheet("color: #5f6368;")
        lay.addWidget(note)
        self.direction = DirectionPicker(folder["type"])
        lay.addWidget(self.direction)
        self.devices = DevicePicker(devices, folder.get("shared_ids", []))
        lay.addWidget(self.devices)
        self.trash = trash_box(folder["versioning"] != "")
        lay.addWidget(self.trash)
        self.keep = keep_box(bool(folder.get("ignore_delete")))
        lay.addWidget(self.keep)
        self.direction.changed.connect(lambda: self.keep.setEnabled(self.direction.value() != "sendonly"))
        self.keep.setEnabled(self.direction.value() != "sendonly")

        # v0.6：かよい窓がしてくれる自動のおまかせ
        auto = QGroupBox("おまかせ（かよい窓が自動でします）")
        al = QVBoxLayout(auto)
        krow = QHBoxLayout()
        krow.addWidget(QLabel("🧹 古いファイルの片付け：種類ごとに新しい順で"))
        self.keep = QSpinBox()
        self.keep.setRange(0, 99)
        self.keep.setSpecialValueText("しない")
        self.keep.setValue(int(extra.get("keep", 0)))
        krow.addWidget(self.keep)
        krow.addWidget(QLabel("件だけ残す"))
        krow.addStretch(1)
        al.addLayout(krow)
        kn = QLabel("配布フォルダ向け。古いものはデスクトップのゴミ箱へ（「送るだけ」ならスマホからも消えます）")
        kn.setWordWrap(True)
        kn.setStyleSheet("color: #5f6368;")
        al.addWidget(kn)
        self.organize = QCheckBox("🖼 届いた写真を「ピクチャ/かよい窓/2026年12月」のように月ごとにコピーして整理する")
        self.organize.setChecked(bool(extra.get("organize")))
        al.addWidget(self.organize)
        al.addWidget(QLabel("📦 このファイルが新しくなったら、自動でこのフォルダに入れる（そだて窓で作った APK など）："))
        self.watch = PathFilePicker(extra.get("watch", ""))
        al.addLayout(self.watch)
        lay.addWidget(auto)

        bb = QDialogButtonBox()
        bb.addButton("保存する", QDialogButtonBox.AcceptRole)
        bb.addButton("やめる", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self):
        return self.name.text().strip(), self.direction.value(), self.devices.value(), self.trash.isChecked()

    def keep_deleted(self):
        return self.keep.isChecked() and self.direction.value() != "sendonly"

    def extra(self):
        return {"keep": self.keep.value(), "organize": self.organize.isChecked(),
                "watch": self.watch.value()}


class NewFolderDialog(QDialog):
    """ひな形から新しい同期フォルダを作る"""

    def __init__(self, parent, devices):
        super().__init__(parent)
        self.setWindowTitle("同期するフォルダを作る")
        self.resize(640, 0)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("何を同期しますか？"))
        self.list = QListWidget()
        for t in TEMPLATES:
            QListWidgetItem(t[0], self.list)
        self.list.setMaximumHeight(190)
        lay.addWidget(self.list)
        self.desc = QLabel()
        self.desc.setWordWrap(True)
        self.desc.setStyleSheet("color: #5f6368;")
        lay.addWidget(self.desc)
        form = QFormLayout()
        self.name = QLineEdit()
        form.addRow("名前", self.name)
        self.path = PathPicker("")
        form.addRow("PC での置き場所", self.path)
        lay.addLayout(form)
        self.name.textEdited.connect(lambda t: self.path.edit.setText(tilde(st.default_folder_path(t))))
        self.direction = DirectionPicker()
        lay.addWidget(self.direction)
        self.devices = DevicePicker(devices)
        lay.addWidget(self.devices)
        self.trash = trash_box()
        lay.addWidget(self.trash)
        note = QLabel("作ると、選んだスマホの Syncthing-Fork に誘いが届きます。スマホでアプリを開いて受け入れてください。")
        note.setWordWrap(True)
        lay.addWidget(note)
        bb = QDialogButtonBox()
        bb.addButton("作る", QDialogButtonBox.AcceptRole)
        bb.addButton("やめる", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.list.currentRowChanged.connect(self.pick)
        self.list.setCurrentRow(0)

    def pick(self, row):
        _, label, path, ftype, desc, *rest = TEMPLATES[row]
        everyone = bool(rest and rest[0])
        for cb in self.devices.boxes.values():
            cb.setChecked(everyone)
        self.name.setText(label)
        self.path.edit.setText(path or (tilde(st.default_folder_path(label)) if label else ""))
        self.direction.set(ftype)
        self.desc.setText(desc)

    def values(self):
        return (self.name.text().strip(), self.path.value(), self.direction.value(),
                self.devices.value(), self.trash.isChecked())


def qr_pixmap(text, scale=8):
    """QR コードを絵にする（python3-qrcode が無ければ None）"""
    try:
        import qrcode
    except ImportError:
        return None
    qr = qrcode.QRCode(border=3, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(text)
    qr.make(fit=True)
    m = qr.get_matrix()
    n = len(m)
    pm = QPixmap(n * scale, n * scale)
    pm.fill(Qt.white)
    p = QPainter(pm)
    p.setPen(Qt.NoPen)
    p.setBrush(Qt.black)
    for y, row in enumerate(m):
        for x, v in enumerate(row):
            if v:
                p.drawRect(QRectF(x * scale, y * scale, scale, scale))
    p.end()
    return pm


class QrDialog(QDialog):
    """このパソコンの ID を QR コードで見せる（スマホで読み取って登録する）"""

    def __init__(self, parent, my_id):
        super().__init__(parent)
        self.setWindowTitle("スマホにこのパソコンを登録する")
        lay = QVBoxLayout(self)
        steps = QLabel(
            "<b>スマホでの手順</b><ol>"
            "<li>Syncthing-Fork を開き、「デバイス」の画面にする</li>"
            "<li>「＋」（デバイスを追加）を押す</li>"
            "<li>デバイス ID の欄の横にある QR コードのマークを押す</li>"
            "<li>この画面の QR コードを読み取って、保存（✓）を押す</li>"
            "</ol>そのあと、かよい窓に「機器の登録の誘い」が出たら［受け入れる］を押してください。")
        steps.setWordWrap(True)
        lay.addWidget(steps)
        pm = qr_pixmap(my_id)
        pic = QLabel()
        pic.setAlignment(Qt.AlignCenter)
        if pm:
            pic.setPixmap(pm)
        else:
            pic.setText("QR コードを出すには、端末で\nsudo apt install python3-qrcode\nを実行してください。")
        lay.addWidget(pic)
        idl = QLabel(my_id)
        idl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        idl.setAlignment(Qt.AlignCenter)
        f = QFont("monospace")
        f.setStyleHint(QFont.Monospace)
        idl.setFont(f)
        lay.addWidget(idl)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Close).setText("閉じる")
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
