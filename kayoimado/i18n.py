"""英語の画面（v0.7）

かよい窓の画面の文字は日本語で書いてある。英語にするときは、
画面に出る直前に、この辞書で日本語を英語に置きかえる。
（ソースの日本語はそのまま読めるように、ひとつひとつ tr() で包まない作り）

  言語の決め方：
    1. 起動オプション --lang en / --lang ja
    2. 環境変数 KAYOIMADO_LANG
    3. 設定（かよい窓の画面右上の「🔤 English / 日本語」ボタン）
    4. どれもなければ、Ubuntu の言語（LANG）が日本語なら日本語、それ以外は英語

訳の改善は大歓迎です（EN に足すだけで反映されます）。
"""
import os
import re

from PySide6.QtCore import QObject, QEvent
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QAbstractButton, QGroupBox, QTabWidget, QTableWidget,
    QListWidget, QComboBox, QLineEdit, QStatusBar, QMessageBox, QInputDialog, QFileDialog,
    QMenu, QSystemTrayIcon,
)
from PySide6.QtGui import QAction

LANG = "ja"

# ---- 画面の文字（そのまま一致したときの訳） ----
EN = {
    # 上の帯・全体
    "かよい窓": "KayoiMado",
    "（お試しモード）": " (demo mode)",
    "Syncthing の様子を調べています…": "Checking Syncthing…",
    "▶ Syncthing を起動する": "▶ Start Syncthing",
    "🌐 詳しい画面（ブラウザ）": "🌐 Advanced (browser)",
    "Syncthing 本来の設定画面をブラウザで開きます": "Opens Syncthing's own settings page in your browser",
    "🌍 外出先・電池": "🌍 Away and battery",
    "家の外でも同期するか、スマホの通信量と電池を守る設定の案内": "Sync outside home or not, and how to save phone data and battery",
    "💾 保存・復元": "💾 Backup",
    "Ubuntu を入れ直すときのために、設定を 1 つのファイルに保存・復元します": "Save all settings to one file (and restore them) for when you reinstall Ubuntu",
    "↻ 今すぐ更新": "↻ Refresh",
    "🔤 English": "🔤 English",
    "🔤 日本語": "🔤 日本語",
    "Syncthing を入れましょう": "Let's install Syncthing",
    "📋 コピー": "📋 Copy",
    "このパソコンの ID（スマホに登録するときに使います）": "This PC's ID (used to register it on your phone)",
    "📱 QR コードでスマホを登録": "📱 Register a phone by QR code",
    "🪄 受付モード（かんたん登録）": "🪄 Reception mode (easy setup)",
    "スマホで QR を読むだけで手順のページが開き、登録は自動で受け入れます": "Scan the QR code with the phone to open a guide page; the phone is accepted automatically",
    "📬 届いている誘い": "📬 Invitations",
    "つないでいる機器": "Devices",
    "✏ 名前を変える": "✏ Rename",
    "一覧で選んだ機器の名前を変えます": "Rename the selected device",
    "⏸ 一時停止": "⏸ Pause",
    "▶ 再開": "▶ Resume",
    "選んだ機器との同期を一時的に止めます（もう一度押すと再開）": "Pause syncing with the selected device (press again to resume)",
    "🗑 この機器を外す": "🗑 Remove device",
    "スマホを買い替えたときなど、登録を消します（ファイルは消えません）": "Remove the registration, e.g. after getting a new phone (no files are deleted)",
    "同期しているフォルダ（ダブルクリックで開きます・クリックで選んで設定を変えられます）":
        "Synced folders (double-click to open, click to select and change settings)",
    "＋ フォルダを作る": "＋ New folder",
    "⚙ 設定を変える": "⚙ Settings",
    "一覧で選んだフォルダの向き・共有相手・ゴミ箱を変えます": "Change direction, sharing and trash for the selected folder",
    "選んだフォルダの同期を一時的に止めます（もう一度押すと再開）": "Pause syncing the selected folder (press again to resume)",
    "🗑 同期をやめる": "🗑 Stop syncing",
    "選んだフォルダの同期をやめます（PC の中のファイルは消えません）": "Stop syncing the selected folder (files on this PC are kept)",
    "📱 スマホの保存先": "📱 Phone paths",
    "スマホで QR を読むと、フォルダごとの保存先の住所をコピーできるページが開きます": "Scan with the phone to open a page where you can copy the path for each folder",
    "🛟 消したファイルを戻す": "🛟 Restore deleted",
    "⚠ 食い違い": "⚠ Conflicts",
    "両方で同じファイルを変えたときにできる「食い違い版」を調べて、どちらを残すか選びます":
        "Find conflict copies (the same file changed on both sides) and choose which one to keep",
    "📋 ようす": "📋 Status",
    "🎁 やりとり（送る・届いたもの）": "🎁 Exchange (send and receive)",
    "🎁 やりとり": "🎁 Exchange",
    "準備中…": "Preparing…",
    "かよい窓を開く": "Open KayoiMado",
    "ログインしたら自動で起動する": "Start automatically at login",
    "終了": "Quit",
    "名前を変える": "Rename",
    "新しい名前": "New name",
    "（共有している相手なし）": "(not shared with anyone)",
    "かよい窓は、同期の仕組みに Syncthing を使います。端末を開いて、次のコマンドを貼り付けて Enter を押してください。":
        "KayoiMado uses Syncthing for syncing. Open a terminal, paste this command and press Enter.",
    "入れ終わったら、上の「▶ Syncthing を起動する」を押してください。": "When it is installed, press “▶ Start Syncthing” above.",
    "まだ機器が登録されていません。上の「📱 QR コードでスマホを登録」から始めましょう。":
        "No devices yet. Start with “📱 Register a phone by QR code” above.",
    "まだ同期するフォルダがありません。下の「＋ フォルダを作る」か、スマホから誘ってください。":
        "No synced folders yet. Use “＋ New folder” below, or invite this PC from your phone.",
    "Syncthing が動き出すと、ここに表示されます。": "This fills in once Syncthing is running.",
    # 表の見出し
    "機器": "Device", "つながり": "Connection", "最後につながった": "Last seen", "アドレス": "Address",
    "フォルダ": "Folder", "向き": "Direction", "様子": "State", "共有している相手": "Shared with",
    "大きさ": "Size", "消したときの備え": "Deleted files", "場所": "Location",
    # 表の中身
    "⇄ 両方向": "⇄ Both ways", "→ このPCから送るだけ": "→ Send only", "← このPCは受け取るだけ": "← Receive only",
    "🔒 暗号化して預かる": "🔒 Encrypted", "✔ 同期済み": "✔ Up to date", "🔍 中身を調べています": "🔍 Scanning",
    "⏳ 調べる順番待ち": "⏳ Waiting to scan", "🔄 同期中": "🔄 Syncing", "🔄 同期の準備中": "🔄 Preparing to sync",
    "⏳ 同期の順番待ち": "⏳ Waiting to sync", "🧹 片付け中": "🧹 Cleaning", "⏳ 片付けの順番待ち": "⏳ Waiting to clean",
    "⚠ エラー": "⚠ Error", "⚠ 止まっています": "⚠ Stopped", "？ わかりません": "? Unknown", "なし": "None",
    "🗑 ゴミ箱あり": "🗑 Trash on", "🗂 古い版を保存": "🗂 Keep old versions", "🗂 段階的に保存": "🗂 Staggered",
    "🗂 外部の仕組み": "🗂 External", "たった今": "just now", "まだ一度もつながっていません": "never connected",
    "🟢 つながっています": "🟢 Connected", "⚪ つながっていません": "⚪ Not connected", "⏸ 一時停止中": "⏸ Paused",
    "いま": "now", "動いていない": "not running", "同期済み": "up to date",
    # 状態
    "● Syncthing が入っていません": "● Syncthing is not installed",
    "かよい窓：Syncthing が動いていません": "KayoiMado: Syncthing is not running",
    "● Syncthing はまだ一度も起動していません": "● Syncthing has never been started",
    "　（3秒ごとに自動で更新します）": "  (refreshes every 3 seconds)",
    "お試しモードなので、実際には変更しません。": "Demo mode: nothing is actually changed.",
    "✔ 受け入れる": "✔ Accept", "今回は断る": "Not now",
    "機器を受け入れる": "Accept device",
    "この機器の名前（例：自分のスマホ、兄のスマホ）": "Name for this device (e.g. My phone, Brother's phone)",
    "名前と置き場所を入れてください。": "Please enter a name and a location.",
    "誘いを断りました（また誘われると表示されます）": "Invitation declined (it will show again if they invite again)",
    "Syncthing が動き出してから使えます。": "Available once Syncthing is running.",
    "名前を変える機器を、一覧でクリックして選んでください。": "Click a device in the list first.",
    "外す機器を、一覧でクリックして選んでください。": "Click the device to remove in the list first.",
    "この機器を外す": "Remove device",
    "機器を、一覧でクリックして選んでください。": "Click a device in the list first.",
    "同期をやめるフォルダを、一覧でクリックして選んでください。": "Click the folder to stop syncing in the list first.",
    "このフォルダの同期をやめる": "Stop syncing this folder",
    "フォルダを、一覧でクリックして選んでください。": "Click a folder in the list first.",
    "食い違いが見つかりました": "Conflicts found",
    "設定を変えるフォルダを、一覧でクリックして選んでください。": "Click a folder in the list first.",
    "見張るファイルがまだありません。できたら自動で入れ始めます。": "The watched file does not exist yet. It will be copied automatically once it appears.",
    "コマンドをコピーしました": "Command copied", "ID をコピーしました": "ID copied",
    "消したファイルを戻せません。「⚙ 設定を変える」でゴミ箱をオンにできます": "Deleted files cannot be restored. Turn on the trash in “⚙ Settings”.",
    "かよい窓は画面の上のアイコンに残って、届いたものを見張っています。終わるときはアイコンのメニューから「終了」を選んでください。":
        "KayoiMado keeps running as an icon and watches for new files. To quit, choose “Quit” from the icon menu.",
    "ログインしたら、かよい窓がトレイで自動的に起動します": "KayoiMado will start in the tray when you log in",
    "新しい機器からの誘い": "Invitation from a new device", "フォルダの共有の誘い": "Folder sharing invitation",
    "パソコンの空き容量が少なくなっています": "This PC is running low on disk space",
    "スマホの Syncthing が止まっているか、同じ Wi-Fi にいない可能性があります": "Syncthing on the phone may be stopped, or the phone is not on the same Wi-Fi",
    "（まだ誰とも共有していません）": "(not shared yet)",
    "自動起動をやめました": "Autostart turned off",
    "一時停止しました": "paused", "再開しました": "resumed",
    "新しい版を配布フォルダに入れました": "New version copied to the distribution folder",
    "そのフォルダはまだこのパソコンにありません": "That folder does not exist on this PC yet",
    # 設定の保存と復元
    "設定の保存と復元": "Backup & restore settings",
    "💾 ファイルに保存する": "💾 Save to a file", "↩ ファイルから戻す": "↩ Restore from a file", "閉じる": "Close",
    "設定の保存先": "Save settings as", "戻す設定ファイル": "Settings file to restore",
    "（記録なし）": "(not recorded)", "お試しモードでは保存しません。": "Nothing is saved in demo mode.",
    "お試しモードでは戻しません。": "Nothing is restored in demo mode.",
    "Ubuntu を入れ直す前に、かよい窓の設定を<b>1 つのファイル</b>に保存しておくと、入れ直したあと［ファイルから戻す］を押すだけで、スマホを登録し直さずに元どおり同期できます。<br><br>保存されるもの：このパソコンの身分証（鍵）、登録した機器とフォルダ、かよい窓の設定（おまかせ・送ったもの・届いたもの）。<br><b>ファイルの中身（写真など）は入りません。</b>中身はスマホから届き直します。":
        "Before reinstalling Ubuntu, save KayoiMado's settings to <b>one file</b>. After reinstalling, press [Restore from a file] and syncing continues as before, without registering your phones again.<br><br>Saved: this PC's identity (key), registered devices and folders, KayoiMado settings (automation, sent and received lists).<br><b>File contents (photos etc.) are not included.</b> They come back from your phones.",
    "⚠ このファイルには鍵が入っています。人に渡したり、ネットに上げたりしないでください。USB メモリや外付け HDD など、パソコンの外にも置いておくと安心です。":
        "⚠ This file contains your key. Do not give it to anyone or upload it. Keeping a copy outside the PC (USB stick, external HDD) is a good idea.",
    "よみがえり窓などのほかのソフトからは、端末で <code>kayoimado --export</code> ／ <code>kayoimado --import ファイル.zip</code> でも使えます。":
        "Other apps (such as YomigaeriMado) can use <code>kayoimado --export</code> / <code>kayoimado --import file.zip</code> in a terminal.",
    "このパソコンの身分証（鍵）と、機器・フォルダの登録を戻しました。": "Restored this PC's identity (key) and the registered devices and folders.",
    "Syncthing の設定が見つかりません。まだ一度も起動していないかもしれません。": "Syncthing settings not found. It may never have been started.",
    # ダイアログ
    "どちらで変えても、両方を同じにそろえます（勉強資料など）": "Changes on either side are mirrored (study notes etc.)",
    "スマホから届いたものをPCに集めます（スマホの写真など）": "Collect files from the phone on this PC (phone photos etc.)",
    "PCのものをスマホに配ります（音楽、DEB・APKなど）": "Hand out files from this PC to phones (music, DEB/APK etc.)",
    "📷 スマホの写真": "📷 Phone photos", "📚 勉強資料": "📚 Study materials", "🎵 音楽（PYAMP）": "🎵 Music (PYAMP)",
    "📦 DEB・APK": "📦 DEB / APK", "🎁 兄とのおくりもの": "🎁 Gifts with my brother", "📚 司法書士クエスト配布": "📚 Shiho Quest distribution",
    "📁 自由に作る": "📁 Custom",
    "スマホで撮った写真を PC に集めます。スマホ側では「カメラ」フォルダを共有してください。": "Collect photos taken with the phone. On the phone, share the “Camera” folder.",
    "PDF やメモを PC とスマホの両方で使います。": "Use PDFs and notes on both the PC and the phone.",
    "PC の音楽をスマホに配ります。": "Copy music from this PC to phones.",
    "PC で作ったアプリ（DEB・APK）をスマホに届けます。": "Deliver apps built on this PC (DEB / APK) to phones.",
    "ここに置いたファイルが、お兄さんのスマホにも届きます。": "Files put here also arrive on your brother's phone.",
    "新しい APK や週刊司法書士ニュースのデータをここに置くと、登録したスマホ全部に届きます。スマホでは Syncthing-Fork で「内部ストレージ/司法書士クエスト」などに保存すると、アプリから読み込みやすくなります。":
        "Put a new APK or news data here and it reaches every registered phone. On the phone, saving it under a fixed folder makes it easy for the app to read.",
    "名前と場所を自分で決めます。": "Choose the name and location yourself.",
    "🗑 ゴミ箱を使う（消したり上書きしたりしたファイルを30日間とっておく）": "🗑 Use trash (keep deleted or overwritten files for 30 days)",
    "同期の向き": "Direction", "共有する相手": "Share with", "📂 選ぶ…": "📂 Choose…", "置き場所を選ぶ": "Choose location",
    "（なし）例：~/development/shiho_quest/build/app/outputs/flutter-apk/app-release.apk": "(none) e.g. ~/project/build/app/outputs/flutter-apk/app-release.apk",
    "📄 選ぶ…": "📄 Choose…", "消す": "Clear", "見張るファイルを選ぶ": "Choose a file to watch",
    "フォルダの誘いを受け入れる": "Accept folder invitation", "名前": "Name", "PC での置き場所": "Location on this PC",
    "受け入れる": "Accept", "やめる": "Cancel",
    "名前を変えても、PC のフォルダの場所やスマホ側の名前は変わりません（かよい窓での呼び名です）。":
        "Renaming does not move the folder or change its name on the phone (it is just KayoiMado's label).",
    "おまかせ（かよい窓が自動でします）": "Automation (KayoiMado does it for you)", "しない": "off",
    "配布フォルダ向け。古いものはデスクトップのゴミ箱へ（「送るだけ」ならスマホからも消えます）":
        "For distribution folders. Old files go to the desktop trash (with “send only” they are also removed from phones)",
    "🖼 届いた写真を「ピクチャ/かよい窓/2026年12月」のように月ごとにコピーして整理する":
        "🖼 Copy arriving photos into monthly folders under Pictures/KayoiMado",
    "保存する": "Save",
    "🛡 相手が消しても、このPCには残す（スマホの容量を空けるために消すとき）": "🛡 Keep files here even if the other side deletes them (to free up phone space)",
    "Syncthing の「Ignore Delete」です。スマホで写真を消しても、パソコンの写真は消えません。\n「このPCから送るだけ」のフォルダでは働きません。": "Syncthing's “Ignore Delete”. Deleting photos on the phone does not delete them on this PC.\nHas no effect on send-only folders.",
    "🛡 消しても残す": "🛡 Keep deleted", "相手が消しても、このPCには残します": "Files deleted on the other side are kept on this PC",
    "📂 APK を選ぶ": "📂 Choose APK",
    "ページから配る、かよい窓スマホ版の APK を選びます（次の受付から使います）": "Choose the KayoiMado for Android APK to offer on the page (used from the next reception)",
    "📱 スマホ版の APK が見つかりません（なくても登録はできます）": "📱 No KayoiMado for Android APK found (registration still works)",
    "かよい窓スマホ版の APK": "KayoiMado for Android APK",
    "次に受付モードを開いたときから、ページで配ります。": "It will be offered on the page from the next reception.",
    "✔ 相手のかよい窓に合わせて、向きを選んでおきました。": "✔ The direction was chosen to match the other KayoiMado.", "同期するフォルダを作る": "Create a synced folder",
    "作ると、選んだスマホの Syncthing-Fork に誘いが届きます。スマホでアプリを開いて受け入れてください。":
        "The selected phones get an invitation in Syncthing-Fork. Open the app on the phone and accept it.",
    "作る": "Create", "スマホにこのパソコンを登録する": "Register this PC on a phone",
    "<b>スマホでの手順</b><ol><li>Syncthing-Fork を開き、「デバイス」の画面にする</li><li>「＋」（デバイスを追加）を押す</li><li>デバイス ID の欄の横にある QR コードのマークを押す</li><li>この画面の QR コードを読み取って、保存（✓）を押す</li></ol>そのあと、かよい窓に「機器の登録の誘い」が出たら［受け入れる］を押してください。":
        "<b>On the phone</b><ol><li>Open Syncthing-Fork and go to “Devices”</li><li>Tap “+” (add device)</li><li>Tap the QR icon next to the Device ID field</li><li>Scan this QR code and tap save (✓)</li></ol>Then, when KayoiMado shows the device invitation, press [Accept].",
    "🧹 古いファイルの片付け：種類ごとに新しい順で": "🧹 Clean up old files: per file type, keep the newest",
    "件だけ残す": " files",
    "📦 このファイルが新しくなったら、自動でこのフォルダに入れる（そだて窓で作った APK など）：":
        "📦 When this file changes, copy it into this folder automatically (e.g. an APK you build):",
    "何を同期しますか？": "What do you want to sync?",
    "QR コードを出すには、端末で\nsudo apt install python3-qrcode\nを実行してください。": "To show QR codes, run\nsudo apt install python3-qrcode\nin a terminal.",
    "まだ機器が登録されていません。": "No devices registered yet.",
    # やりとり
    "📥 ここにファイルをドラッグ＆ドロップすると送ります": "📥 Drag and drop files here to send them",
    "送る": "Send", "📂 ファイルを選んで送る": "📂 Choose files to send", "🗂 送り先のフォルダを開く": "🗂 Open destination folder",
    "📄 開く": "📄 Open", "🗂 入っているフォルダを開く": "🗂 Show in folder", "📋 別の場所にコピー": "📋 Copy elsewhere",
    "届いたファイルを、同期していない場所にコピーして保管します": "Copy received files to a place that is not synced",
    "一覧を空にする": "Clear list", "一覧から消すだけで、ファイルは消しません": "Only clears the list; files are kept",
    "📬 届いたもの": "📬 Received", "記録を空にする": "Clear history", "📤 送ったもの": "📤 Sent",
    "送るファイルを選ぶ": "Choose files to send", "コピー先を選ぶ": "Choose destination", "送り先：": "Send to:",
    "ダブルクリックで開きます（写真はながめ窓、音楽は PYAMP、DEB はいれ窓が入っていれば、そちらで開きます）":
        "Double-click to open (photos in NagameMado, music in PYAMP, DEBs in IreMado, if installed)",
    "送ったものと、相手に届いたかの記録です（✔ が付いたら届いています）": "What you sent and whether it arrived (✔ = delivered)",
    "送り先がありません。「📋 ようす」で、相手と共有したフォルダを作ってください（ひな形「🎁 兄とのおくりもの」がおすすめです）。":
        "No destination yet. Create a folder shared with the other person in “📋 Status”.",
    "送り先がありません。先に相手と共有するフォルダを作ってください。": "No destination yet. Create a shared folder first.",
    "そのファイルは、もう送り先のフォルダに入っています。": "That file is already in the destination folder.",
    "まだ何も送っていません。上の枠にドラッグ＆ドロップすると、ここに記録されます。": "Nothing sent yet. Drop files on the box above and they are listed here.",
    "送ったものの記録を空にしますか？（ファイルは消えません）": "Clear the sent history? (Files are kept)",
    "まだ何も届いていません。相手から届くと、ここに並びます。": "Nothing received yet. Files from others are listed here.",
    "コピーするファイルを一覧で選んでください。": "Select the files to copy in the list.",
    "一覧を空にしますか？（ファイルそのものは消えません）": "Clear the list? (Files are kept)",
    "このファイルは今はありません（移動されたか消されました）": "This file is gone (moved or deleted)",
    "そのファイルは今はありません": "That file is gone",
    # 外出先・電池
    "🌍 外出先と電池の設定": "🌍 Away and battery settings",
    "パソコン側：家の外にいるスマホとも同期しますか？": "On this PC: sync with phones outside your home?",
    "🏠 家の中だけ（同じ Wi-Fi のときだけ同期する）": "🏠 Home only (sync only on the same Wi-Fi)",
    "🌍 外出先でも（スマホがモバイル回線でも同期する）": "🌍 Also away (sync over mobile data too)",
    "「外出先でも」にすると、Syncthing の中継サーバーを通ってつながります。中身は最初から暗号化されているので、中継サーバーにも中は見えません。<br>「家の中だけ」にすると、外へは一切出ません（事務所モードの考え方と同じです）。":
        "With “Also away”, devices connect through Syncthing relay servers. Data is encrypted end to end, so relays cannot see it.<br>With “Home only”, nothing leaves your home network.",
    "スマホ側：通信量と電池を守る設定（Syncthing-Fork）": "On the phone: save data and battery (Syncthing-Fork)",
    "Syncthing-Fork の<b>設定 → 動作条件（Run conditions）</b>で、次のように選べます。<ul><li><b>Wi-Fi のときだけ動かす</b>：モバイル回線の通信量を使いません（おすすめ）</li><li><b>充電中だけ動かす</b>：電池を減らしたくないとき。夜に充電しながら同期します</li><li><b>決まった Wi-Fi だけ</b>：家の Wi-Fi の名前を選んでおくと、外の Wi-Fi では動きません</li></ul>お兄さんのスマホには「Wi-Fi のときだけ」をおすすめします。<br>（Syncthing-Fork の版によって、項目の名前が少し違うことがあります）":
        "In Syncthing-Fork, <b>Settings → Run conditions</b>:<ul><li><b>Wi-Fi only</b>: no mobile data used (recommended)</li><li><b>Only while charging</b>: saves battery; syncs at night while charging</li><li><b>Specific Wi-Fi only</b>: pick your home Wi-Fi name</li></ul>(Item names differ slightly between versions.)",
    "外出先でも同期するようにしました。": "Now syncing away from home too.",
    "家の中だけで同期するようにしました。": "Now syncing at home only.",
    # 受付モード
    "スマホを<b>このパソコンと同じ Wi-Fi</b> につないで、カメラでこの QR コードを読み取ってください。<br>スマホに手順のページが開きます。受付中に届いた登録は、かよい窓が自動で受け入れます。":
        "Connect the phone to <b>the same Wi-Fi as this PC</b> and scan this QR code with its camera.<br>A guide page opens on the phone. Registrations arriving during reception are accepted automatically.",
    "受け入れたら、このフォルダをスマホと共有する": "After accepting, share these folders with the phone",
    "ページが開かないときは：スマホが同じ Wi-Fi か確かめてください。ファイアウォール（ufw）を使っている場合は、ポートを開ける必要があります。":
        "If the page does not open, check the phone is on the same Wi-Fi. If you use a firewall (ufw), the port must be opened.",
    "受付を終わる": "End reception", "登録する機器の名前：": "Name for the new device:", "受け入れた機器：": "Accepted devices:",
    "受付は終わりました": "Reception has ended",
    "スマホで Syncthing-Fork のフォルダの保存先（ディレクトリ）を決めるときに使います。<br>スマホを<b>同じ Wi-Fi</b> につないで、カメラでこの QR コードを読み取ってください。<br>フォルダごとに［住所をコピー］ボタンが並んだページが開きます。":
        "Use this when choosing a folder's directory in Syncthing-Fork.<br>Connect the phone to <b>the same Wi-Fi</b> and scan this QR code.<br>A page opens with a [Copy path] button for each folder.",
    "案内ページを開けませんでした（使えるポートがありません）": "Could not open the guide page (no free port)",
    "載せるフォルダ：": "Folders on the page:",
    "（まだフォルダがありません。あとで「＋ フォルダを作る」で共有できます）": "(No folders yet. You can share one later with “＋ New folder”.)",
    "QR コードを出すには python3-qrcode を入れてください": "Install python3-qrcode to show QR codes",
    # 安心機能
    "↩ 元の場所に戻す": "↩ Restore", "📂 ゴミ箱フォルダを開く": "📂 Open trash folder", "👀 両方開いて見比べる": "👀 Open both to compare",
    "元のほうを残す": "Keep original", "食い違い版を残す": "Keep conflict copy",
    "ゴミ箱をオンにしたフォルダでは、消したり上書きしたりしたファイルが30日間とってあります。<br>戻したいファイルを選んで［↩ 元の場所に戻す］を押してください。":
        "In folders with the trash on, deleted or overwritten files are kept for 30 days.<br>Select files and press [↩ Restore].",
    "フォルダ：": "Folder:", "（ゴミ箱オフ）": " (trash off)", "ファイル": "File", "ゴミ箱に入った時刻": "Moved to trash",
    "同期しているフォルダがありません。": "No synced folders.", "戻すファイルを選んでください。": "Select files to restore.",
    "このフォルダのゴミ箱はまだありません。": "This folder has no trash yet.",
    "PC とスマホの両方で同じファイルを変えると、片方が「食い違い版」として残ります。<br>どちらを残すか選んでください。選ばなかったほうは<b>デスクトップのゴミ箱</b>に入るので、あとから戻せます。":
        "When the same file is changed on both the PC and the phone, one becomes a “conflict copy”.<br>Choose which to keep. The other goes to the <b>desktop trash</b>, so you can get it back.",
    "元のほう": "Original", "食い違い版": "Conflict copy", "食い違いはありません。安心してください。": "No conflicts. All good.",
    "一覧からファイルを選んでください。": "Select a file in the list.",
    "このフォルダのゴミ箱は空です。（ゴミ箱がオフのフォルダは「⚙ 設定を変える」でオンにできます）": "This folder's trash is empty. (Turn the trash on in “⚙ Settings”.)",
    "同じ名前があります": "Same name exists", "ゴミ箱に入れられませんでした。": "Could not move to trash.",
    # Syncthing
    "Syncthing の設定ファイルに GUI の項目が見つかりません。": "No GUI section in Syncthing's config file.",
    "Syncthing が入っていません。": "Syncthing is not installed.",
    "Syncthing を起動しました（自動起動の設定はできませんでした）。": "Syncthing started (autostart could not be set up).",
    "このパソコン": "This PC",
    # ひな形の名前（新しく作るフォルダの名前の欄に入る）
    "スマホの写真": "Phone photos", "勉強資料": "Study materials", "音楽": "Music",
    "兄とのおくりもの": "Gifts with my brother",
    "自分のスマホ": "My phone", "兄のスマホ": "Brother's phone", "母のスマホ": "Mother's phone",
    "新しいスマホ": "New phone", "自宅のパソコン": "Home PC", "Syncthing の設定ファイルが見つかりません。": "Syncthing's config file was not found.",
    "Syncthing を起動しました。次からはパソコンを起動すると自動で動きます。": "Syncthing started. From now on it starts with your PC.",
    "Syncthing が動いていないようです。": "Syncthing does not seem to be running.",
    "Syncthing に合言葉（API キー）を断られました。": "Syncthing rejected the API key.",
}

# ---- 組み立てた文（f-string）の訳。先に全体をこの形と照らし合わせる ----
PATTERNS = [
    (r"^(\d+)日前$", r"\1 days ago"), (r"^(\d+)分前$", r"\1 min ago"), (r"^(\d+)時間前$", r"\1 h ago"),
    (r"^● Syncthing は動いています (.*)$", r"● Syncthing is running \1"),
    (r"^「(.+)」を作りました$", r"Created “\1”"),
    (r"^🎁 やりとり（新着 (\d+)）$", r"🎁 Exchange (\1 new)"),
    (r"^同期中（(.+)）$", r"Syncing (\1)"),
    (r"^📁 (.+) から「(.+)」フォルダの共有の誘いが届いています$", r"📁 \1 invites you to share the folder “\2”"),
    (r"^「(.+)」を受け入れました。同期が始まります$", r"Accepted “\1”. Syncing starts"),
    (r"^「(.+)」を外しました$", r"Removed “\1”"),
    (r"^「(.+)」の同期をやめました（ファイルはそのまま残っています）$", r"Stopped syncing “\1” (files are kept)"),
    (r"^⚠ 食い違い（(\d+)件）$", r"⚠ Conflicts (\1)"),
    (r"^(\d+)件のファイルで、どちらを残すか選んでください$", r"Choose which version to keep for \1 file(s)"),
    (r"^「(.+)」の設定を保存しました$", r"Saved settings for “\1”"),
    (r"^思わぬエラー：(.*)$", r"Unexpected error: \1"),
    (r"^  (\d+)%（残り (\d+) 件・(.+)）$", r"  \1% (\2 files, \3 left)"),
    (r"^(.+)（(\d+) 件）$", r"\1 (\2 files)"),
    (r"^「(.+)」がつながりたがっています。かよい窓で受け入れてください$", r"“\1” wants to connect. Accept it in KayoiMado"),
    (r"^(.+) から「(.+)」の誘いが届いています$", r"\1 invites you to share “\2”"),
    (r"^📱 新しい機器「(.+)」が、このパソコンとつながりたがっています$", r"📱 New device “\1” wants to connect to this PC"),
    (r"^「(.+)」を登録しました$", r"Registered “\1”"),
    (r"^「(.+)」に変えました$", r"Renamed to “\1”"),
    (r"^空き (.+)$", r"\1 free"),
    (r"^残り (.+) です。写真の同期などで足りなくなる前に整理してください$", r"Only \1 left. Please free up space before photo syncing fills it"),
    (r"^「(.+)」との同期を(一時停止しました|再開しました)$", lambda m: f"Syncing with “{m[1]}” {T(m[2])}"),
    (r"^「(.+)」の同期を(一時停止しました|再開しました)$", lambda m: f"Syncing of “{m[1]}” {T(m[2])}"),
    (r"^🧹 「(.+)」の古いファイルを (\d+) 件片付けました（ゴミ箱へ）$", r"🧹 Moved \2 old file(s) from “\1” to the trash"),
    (r"^📦 「(.+)」に (.+) を入れました$", r"📦 Copied \2 into “\1”"),
    (r"^今までの設定は (.+) に残しました。$", r"Your previous settings were kept in \1."),
    (r"^保存しました：\n(.+)$", r"Saved:\n\1"),
    (r"^⚠ 「(.+)」の場所 (.+) を作れませんでした。$", r"⚠ Could not create “\1” at \2."),
    (r"^空のフォルダを作りました：(.+)。スマホとつながると、中身が届きます。$", r"Created empty folders: \1. Contents arrive when the phones connect."),
    (r"^🛡 消しても残す・(.+)$", lambda m: "🛡 Keep deleted · " + T(m[1])),
    (r"^「(.+)」の設定$", r"Settings for “\1”"),
    (r"^📱 スマホ版：ページからダウンロードできます（(.+)）$", r"📱 KayoiMado for Android: downloadable from the page (\1)"),
    (r"^<b>(.+)</b> から「<b>(.+)</b>」フォルダの共有の誘いが届いています。<br>PC のどこに置くかと、同期の向きを決めてください。$",
     r"<b>\1</b> invites you to share the folder “<b>\2</b>”.<br>Choose where to keep it on this PC and the sync direction."),
    (r"^(.*?)(\d+)件届きました$", r"\1\2 file(s) arrived"),
    (r"^(\d+) 件を「(.+)」に入れています…$", r"Copying \1 file(s) into “\2”…"),
    (r"^(\d+) 件を「(.+)」に入れました。相手のスマホにつながると届きます。$", r"Copied \1 file(s) into “\2”. They arrive when the other phone connects."),
    (r"^(.+) にコピーしました$", r"Copied to \1"),
    (r"^送り先の場所：(.+)　— 相手のスマホでは Syncthing-Fork の同じフォルダに届きます。$", r"Destination: \1 — on the other phone it arrives in the same Syncthing-Fork folder."),
    (r"^(.+)で開きました$", r"Opened in \1"),
    (r"^✔ (.+)：届いています$", r"✔ \1: delivered"),
    (r"^(.+)に届きました ✔$", r"Delivered to \1 ✔"),
    (r"^✔ (.+)に届きました（「(.+)」の (\d+) 件）$", r"✔ Delivered to \1 (\3 file(s) in “\2”)"),
    (r"^「(.+)」に入れた (\d+) 件$", r"\2 file(s) put in “\1”"),
    (r"^⚪ (.+)：つながったら届けます(.*)$", lambda m: f"⚪ {m[1]}: will deliver when connected{T(m[2])}"),
    (r"^⏳ (.+)：届けています (.*?)(（残り\d+件）)?$", lambda m: f"⏳ {m[1]}: delivering {m[2]}{T(m[3] or '')}"),
    (r"^（残り(\d+)件）$", r" (\1 left)"), (r"^・残り(\d+)件$", r" · \1 left"),
    (r"^⏳ 受付中：あと (\d+)分(\d+)秒$", r"⏳ Reception open: \1:\2 left"),
    (r"^⏳ ページを開いている時間：あと (\d+)分(\d+)秒$", r"⏳ Page open: \1:\2 left"),
    (r"^スマホのブラウザで開く住所：(.+)$", r"Address to open in the phone's browser: \1"),
    (r"^🪄 「(.+)」を自動で受け入れました$", r"🪄 Accepted “\1” automatically"),
    (r"^自動の受け入れに失敗しました：(.*)$", r"Automatic accept failed: \1"),
    (r"^(\d+) 件を元の場所に戻しました。$", r"Restored \1 file(s)."),
    (r"^(\d+) 件あります。新しい時刻のほうが、あとから変えたものです。$", r"\1 found. The newer time is the later change."),
    (r"^(\d+) 件あります。$", r"\1 found."),
    (r"^Syncthing を起動できませんでした：(.*)$", r"Could not start Syncthing: \1"),
    (r"^Syncthing からエラーが返りました（(.+)）。$", r"Syncthing returned an error (\1)."),
] 
PATTERNS = [(re.compile(p, re.S), r) for p, r in PATTERNS]

# 文の一部（組み立て文の残りや長い確認文）の置きかえ。長いものから順に
FRAGMENTS = {
    "」の登録を外しますか？": "”: remove this device?",
    "・この機器とは、もう同期しなくなります": "• This device will no longer sync",
    "・PC とスマホにあるファイルは、どちらも消えません": "• Files on the PC and the phone are not deleted",
    "・また使うときは、受付モードで登録し直せます": "• To use it again, register it with reception mode",
    "」の同期をやめますか？": "”: stop syncing this folder?",
    "場所：": "Location: ", "共有している相手：": "Shared with: ",
    "・PC の中のファイルは消えません（フォルダはそのまま残ります）": "• Files on this PC are kept (the folder stays)",
    "・スマホの中のファイルも消えません": "• Files on the phone are kept too",
    "・スマホの Syncthing-Fork にはフォルダが残るので、いらなければスマホ側でも削除してください": "• The folder stays in Syncthing-Fork; remove it there too if you don't need it",
    "・スマホ側で残したままだと、また「共有の誘い」が届くことがあります（そのときは［今回は断る］で大丈夫です）": "• If it stays on the phone, an invitation may come again (just press [Not now])",
    "」は今もあります。": "” still exists.",
    "［はい］今あるものと入れ替える（今あるものはゴミ箱へ）": "[Yes] Replace the current one (it goes to the trash)",
    "［いいえ］「〜（戻したもの）」という名前で戻す": "[No] Restore it as “… (restored)”",
    "」を戻せませんでした。": "” could not be restored.",
    "」で保存した設定に戻します。": "” will be restored.",
    "今の Syncthing の設定は入れ替わります（念のため、今の設定も残しておきます）。続けますか？": "The current Syncthing settings will be replaced (a copy is kept). Continue?",
    "このファイルは読めません：": "Cannot read this file: ",
    "かよい窓の設定ファイルではないようです（": "This is not a KayoiMado settings file (",
    " がありません）。": " missing).",
    "お試しモードなので、実際には送りません。": "Demo mode: nothing is actually sent.",
    " 件まで入れたところで、うまくいきませんでした。": " file(s) copied, then something went wrong.",
    "自動起動の設定ができませんでした。": "Could not set up autostart.",
    "うまくいきませんでした。": "That did not work.",
    "フォルダを作れませんでした。": "Could not create the folder.",
    "コピーできませんでした。": "Could not copy.",
    "保存できませんでした。": "Could not save.",
    "見張るファイルをコピーできませんでした：": "Could not copy the watched file: ",
    "エラー：": "Error: ", "最終確認：": "Last checked: ", "つながっている機器：": "Connected devices: ",
    "」フォルダ": "” folder", "」へ）": "”)", "」へ ": "” ", "から　": " — ", "件（": " file(s) (",
    "（戻したもの）": " (restored)", "（前のもの）": " (previous)", "（入れ替え前）": " (before replace)",
    "（ありません）": "(none)", "おくりもの": "gifts", "ながめ窓": "NagameMado", "いれ窓": "IreMado",
    "フォルダ：": "Folders:", "件": "", "、": ", ", "。": ". ", "「": "“", "」": "”", "（": " (", "）": ")",
    "：": ": ", "・": "• ",
}
_FRAG = sorted(list(FRAGMENTS.items()) + [(k, v) for k, v in EN.items() if len(k) >= 4 and "\n" not in k],
               key=lambda kv: -len(kv[0]))
_JP = re.compile(r"[぀-ヿ一-鿿「」（）]")
_cache = {}


def choose(argv, settings_lang=None):
    """使う言語を決める"""
    global LANG
    lang = None
    if "--lang" in argv:
        i = argv.index("--lang")
        if i + 1 < len(argv):
            lang = argv[i + 1]
    lang = lang or os.environ.get("KAYOIMADO_LANG") or settings_lang
    if lang not in ("ja", "en"):
        sys_lang = os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
        lang = "ja" if sys_lang.startswith("ja") else "en"
    LANG = lang
    return lang


def T(s, exact=False):
    """日本語の文字を英語に（日本語モードではそのまま）"""
    if LANG != "en" or not isinstance(s, str) or not s or not _JP.search(s):
        return s
    if s in EN:
        return EN[s]
    if s.startswith(("/", "~")):
        return s
    key = (s, exact)
    if key in _cache:
        return _cache[key]
    out = None
    for rx, rep in PATTERNS:
        m = rx.match(s)
        if m:
            out = rep(m) if callable(rep) else m.expand(rep)
            break
    if out is None and exact:
        out = s
    if out is None:
        # 行ごとに訳してみて、残りは部分の置きかえ
        lines = s.split("\n")
        if len(lines) > 1:
            out = "\n".join(T(x) for x in lines)
        else:
            out = s
            for k, v in _FRAG:
                if k in out:
                    out = out.replace(k, v)
    if len(_cache) > 2000:
        _cache.clear()
    _cache[key] = out
    return out


# ---- Qt の部品に組み込む ----

def _wrap(cls, name, conv):
    orig = getattr(cls, name)

    def f(self, *a, **k):
        return orig(self, *conv(a), **k)
    setattr(cls, name, f)


def _first(a):
    return (T(a[0]),) + tuple(a[1:]) if a and isinstance(a[0], str) else a


def _second(a):
    return (a[0], T(a[1])) + tuple(a[2:]) if len(a) > 1 and isinstance(a[1], str) else a


def _exact_first(a):
    return (T(a[0], exact=True),) + tuple(a[1:]) if a and isinstance(a[0], str) else a


def _static(cls, name, idx):
    """QMessageBox.question(parent, title, text, ...) などの静的関数"""
    orig = getattr(cls, name)

    def f(*a, **k):
        a = list(a)
        for i in idx:
            if i < len(a) and isinstance(a[i], str):
                a[i] = T(a[i])
        return orig(*a, **k)
    setattr(cls, name, staticmethod(f))


class _Polisher(QObject):
    """部品が最初に表示されるときに、作ったときの文字を訳す"""

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Polish, QEvent.Show) and isinstance(obj, QWidget) and not obj.property("kayoi_tr"):
            obj.setProperty("kayoi_tr", True)
            try:
                translate_widget(obj)
            except RuntimeError:
                pass
        return False


def translate_widget(w):
    if w.isWindow() and w.windowTitle():
        w.setWindowTitle(w.windowTitle())
    if w.toolTip():
        w.setToolTip(w.toolTip())
    if isinstance(w, (QLabel, QAbstractButton)) and w.text():
        w.setText(w.text())
    if isinstance(w, QGroupBox) and w.title():
        w.setTitle(w.title())
    if isinstance(w, QLineEdit) and w.placeholderText():
        w.setPlaceholderText(w.placeholderText())
    if isinstance(w, QTabWidget):
        for i in range(w.count()):
            w.setTabText(i, w.tabText(i))
            w.setTabToolTip(i, T(w.tabToolTip(i)))
    if isinstance(w, QTableWidget):
        for i in range(w.columnCount()):
            it = w.horizontalHeaderItem(i)
            if it:
                it.setText(T(it.text()))
    if isinstance(w, QListWidget):
        for i in range(w.count()):
            it = w.item(i)
            it.setText(T(it.text()))
    if isinstance(w, QComboBox):
        for i in range(w.count()):
            w.setItemText(i, T(w.itemText(i)))
    if isinstance(w, QMenu):
        for a in w.actions():
            a.setText(T(a.text()))


def install(app):
    """英語モードなら、画面の部品に訳を組み込む"""
    if LANG != "en":
        return
    for cls in (QLabel, QAbstractButton, QAction):
        _wrap(cls, "setText", _first)
    _wrap(QWidget, "setWindowTitle", _first)
    _wrap(QWidget, "setToolTip", _first)
    _wrap(QAction, "setToolTip", _first)
    _wrap(QGroupBox, "setTitle", _first)
    _wrap(QLineEdit, "setPlaceholderText", _first)
    _wrap(QLineEdit, "setText", _exact_first)
    _wrap(QStatusBar, "showMessage", _first)
    _wrap(QTabWidget, "setTabText", _second)
    _wrap(QTabWidget, "setTabToolTip", _second)
    orig_list_add = QListWidget.addItem

    def list_add(self, item, *a):
        if isinstance(item, str):
            item = T(item)
        elif item is not None and item.text():
            item.setText(T(item.text()))
        return orig_list_add(self, item, *a)
    QListWidget.addItem = list_add
    _wrap(QComboBox, "addItem", lambda a: _first(a) if a and isinstance(a[0], str) else _second(a))
    _wrap(QMenu, "addAction", lambda a: _first(a) if a and isinstance(a[0], str) else a)
    _wrap(QSystemTrayIcon, "setToolTip", _first)
    _wrap(QSystemTrayIcon, "showMessage", lambda a: tuple(T(x) if isinstance(x, str) else x for x in a))

    orig_add = QTabWidget.addTab

    def add_tab(self, widget, *a):
        a = tuple(T(x) if isinstance(x, str) else x for x in a)
        return orig_add(self, widget, *a)
    QTabWidget.addTab = add_tab

    orig_headers = QTableWidget.setHorizontalHeaderLabels
    QTableWidget.setHorizontalHeaderLabels = lambda self, labels: orig_headers(self, [T(x) for x in labels])
    orig_set_item = QTableWidget.setItem

    def set_item(self, r, c, item):
        if item is not None and item.text():
            item.setText(T(item.text(), exact=True))
            if item.toolTip():
                item.setToolTip(T(item.toolTip()))
        return orig_set_item(self, r, c, item)
    QTableWidget.setItem = set_item

    for name in ("question", "information", "warning", "critical"):
        _static(QMessageBox, name, (1, 2))
    _static(QInputDialog, "getText", (1, 2))
    for name in ("getSaveFileName", "getOpenFileName", "getOpenFileNames", "getExistingDirectory"):
        _static(QFileDialog, name, (1,))

    app._kayoi_polisher = _Polisher(app)
    app.installEventFilter(app._kayoi_polisher)
