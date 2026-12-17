# かよい窓（KayoiMado）

Ubuntu のパソコンと Android スマホのあいだで、ファイルをかんたんに行き来させる「窓シリーズ」のソフトです。
同期のしくみには実績のある [Syncthing](https://syncthing.net/) を使い、その上に日本語のわかりやすい画面をかぶせています。

「Samba の設定でつまずいた」「スマホとパソコンのファイルのやりとりが面倒」という人のために作りました。

**English:** KayoiMado is a friendly front end for Syncthing (Japanese and English UI) that makes file sync between Ubuntu and Android phones easy — including a "reception mode" where a phone just scans a QR code to get step-by-step instructions and is accepted automatically. Ports to Windows / macOS and new ideas are very welcome — feel free to fork it! The UI switches to English automatically when your Ubuntu is not in Japanese (or use the 🔤 English button, or `kayoimado --lang en`). Better translations are welcome in `kayoimado/i18n.py`.

![かよい窓のメイン画面](docs/screenshot-1-main.png)

## できること（v0.9）

- **ようす**：Syncthing が動いているか、スマホがつながっているか、フォルダの同期の進み具合を日本語で表示（止まっていればボタン1つで起動）
- **🪄 受付モード（かんたん登録）**：スマホで QR コードを読むと日本語の手順ページが開き、届いた登録は自動で受け入れ、フォルダの共有まで済ませます
- **📱 スマホの保存先**（v0.6.1）：スマホで QR を読むと、フォルダごとの保存先の住所を［住所をコピー］で写せるページが開きます（Syncthing-Fork のディレクトリの欄に貼るだけ）。カメラの写真やダウンロードなど、スマホの主なフォルダの住所も載っています
- **届いている誘い**：スマホからの「機器の登録」「フォルダの共有」の誘いを日本語で知らせ、ボタン1つで受け入れ（置き場所・向き・ゴミ箱も選べます）
- **やりとり**：ファイルをドラッグ＆ドロップで家族のスマホへ送る、相手に届いたかを確認（届いたら通知）、相手から届いたら通知、届いたものの一覧（受け取り箱）
- **安心機能**（v0.5）：消したファイルをゴミ箱から戻す、食い違いを見つけて残すほうを選ぶ、機器やフォルダの一時停止、機器を外す
- **おまかせ**（v0.6）：配布フォルダの古いファイルを片付ける（新しい N 件だけ残す）、そだて窓で作った APK などが新しくなったら自動で配布、届いた写真を月ごとに整理、空き容量の見張り
- **窓シリーズで開く**（v0.6）：届いた写真はながめ窓、音楽は PYAMP、DEB はいれ窓で開きます
- **送ったものの記録**（v0.6）：いつ・何を・誰に送って、いつ届いたかがわかります
- **外出先・電池**（v0.6）：家の中だけで同期するか外出先でも同期するかの切り替えと、スマホの通信量・電池を守る設定の案内
- **トレイ常駐**（v0.5）：窓を閉じても見張りを続け、誘いや届いたものを通知。ログインしたら自動で起動もできます
- **🛡 消しても残す**（v0.9.1）：スマホで写真を消して容量を空けても、パソコンの写真は残せます。旅先からホテルの Wi-Fi で写真を家のパソコンへ送り、スマホを空けておく、といった使い方ができます（［🌍 外出先・電池］で「外出先でも」に）
- **💾 設定の保存と復元**（v0.7）：Ubuntu を入れ直す前に設定を 1 つのファイルに保存しておけば、入れ直したあとスマホを登録し直さずに元どおり同期できます（`kayoimado --export` ／ `--import` で、よみがえり窓などからも使えます）
- **受付モードがひと続きに**（v0.7）：スマホを受け入れると、そのスマホに届くフォルダと保存先の住所が、手順ページの中にそのまま出ます
- **🔤 English**（v0.7）：英語の画面に切りかえられます（v0.9 からスマホに出す案内ページも英語に）
- **📱 かよい窓スマホ版**（v0.8〜、`phone/`）：Syncthing-Fork の前に立つ日本語アプリ。誘いを［受け入れる］だけで保存先も向きも自動、カメラの写真をボタン 1 つでパソコンへ。受付モードのページから、パソコンが直接配ります（v0.9）
- **フォルダ**：ひな形から作る（スマホの写真・勉強資料・音楽・DEB/APK・兄とのおくりもの・司法書士クエスト配布）、名前・向き・共有する相手・ゴミ箱を変える、同期をやめる
- 機器の名前を変える、このパソコンの ID を QR コードで表示
- お試しモード（`kayoimado --demo`）：Syncthing がなくても、作り物のデータで画面を見られます

| 受付モード（PC） | 手順ページ（スマホ） |
|---|---|
| ![受付モード](docs/screenshot-3-reception.png) | ![スマホの手順ページ](docs/screenshot-5-phone.png) |

| やりとり | 誘いの受け入れ |
|---|---|
| ![やりとり](docs/screenshot-2-exchange.png) | ![誘いの受け入れ](docs/screenshot-4-accept.png) |

| 消したファイルを戻す | 食い違い |
|---|---|
| ![消したファイルを戻す](docs/screenshot-6-restore.png) | ![食い違い](docs/screenshot-7-conflict.png) |

| 設定の保存と復元 | 英語の画面 |
|---|---|
| ![設定の保存と復元](docs/screenshot-10-backup.png) | ![English](docs/screenshot-11-english.png) |

| フォルダの設定とおまかせ | 外出先・電池 |
|---|---|
| ![フォルダの設定](docs/screenshot-8-settings.png) | ![外出先・電池](docs/screenshot-9-away.png) |

## インストール

[Releases](https://github.com/kenjiiida-commits/KayoiMado/releases) から `kayoimado_0.9.1_all.deb` をダウンロードして、端末で次を実行します（いれ窓でダブルクリックしても入れられます）。

```sh
sudo apt install ./kayoimado_0.9.1_all.deb
```

Syncthing などの必要なものも一緒に入ります。入れたら、アプリの一覧から「かよい窓」を開いてください。

ソースから動かす場合：

```sh
sudo apt install syncthing python3-pyside6.qtwidgets python3-qrcode libnotify-bin
git clone https://github.com/kenjiiida-commits/KayoiMado.git
cd KayoiMado
python3 -m kayoimado
```

スマホには F-Droid から **Syncthing-Fork** を入れます（受付モードの手順ページにも入手先のボタンがあります）。

## スマホをつなぐ手順（おすすめ：受付モード）

1. かよい窓で「🪄 受付モード（かんたん登録）」を押し、登録する名前（例：兄のスマホ）と共有するフォルダを選ぶ
2. スマホを同じ Wi-Fi につなぎ、カメラで QR コードを読む → 手順のページが開く
3. ページの案内どおりに Syncthing-Fork を入れ、PC の ID をコピーして登録する
4. かよい窓が自動で受け入れ、フォルダの共有の誘いがスマホに届くので、Syncthing-Fork で受け入れる

案内ページは家の Wi-Fi の中からしか見えず、10分で閉じます。家の外からの誘いは自動では受け入れません。

## これからの予定

| 版 | 内容 |
|---|---|
| v0.1 ✅ | Syncthing の様子を日本語で表示 |
| v0.2 ✅ | QR コードで登録、届いた誘いの受け入れ、フォルダをひな形から作成、同期の向き・ゴミ箱の設定 |
| v0.3 ✅ | 兄（家族）とのやりとり：ドラッグで送る、届いたら通知、受け取り箱 |
| v0.4 ✅ | 受付モード（QR で手順ページ＋自動受け入れ） |
| v0.5 ✅ | 安心機能（ゴミ箱から戻す・食い違い・一時停止・機器を外す）、届いた確認、トレイ常駐と自動起動 |
| v0.6 ✅ | 送ったものの記録、古いファイルの片付け、APK の自動配布、写真の整理、窓シリーズで開く、空き容量、外出先・電池の設定 |
| v0.7 ✅ | 設定の保存と復元、受付モードと保存先をひと続きに、英語の画面 |
| v0.8 ✅ | かよい窓 スマホ版の最小版（`phone/`）：誘いを［受け入れる］だけで保存先も自動 → [設計メモ](docs/smartphone-plan.md) |
| v0.9 ✅ | 受付ページからスマホ版を配る、向きの目印、カメラかんたん設定、スマホのページの英語版 |
| いつか | 事務所モード：事務所の中だけでつなぐ設定（外部の中継を使わない）、PC どうしの受け渡し |

## やってみたいけど手が回らないこと（手伝ってくれる人を歓迎します）

- Windows 版・Mac 版（PySide6 なので移植しやすいはずです。Syncthing まわりは `kayoimado/syncthing.py` にまとめてあります）
- 英語の訳の改善、ほかの言語（`kayoimado/i18n.py` の辞書に足すだけです）
- スマホ側のかんたん設定アプリ（[設計メモ](docs/smartphone-plan.md)。Flutter で作る予定ですが、先に作ってくれる人も歓迎）

改造・提案は大歓迎です。フォークして自由に作り変えてください。アイデアは Discussions へどうぞ。

## ライセンス

MIT License — 作者：飯田顕治（Kenji Iida）
