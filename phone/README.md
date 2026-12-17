# かよい窓 スマホ版（KayoiMado for Android）

スマホの [Syncthing-Fork](https://github.com/Catfriend1/syncthing-android) の前に立つ、日本語の窓口アプリです（v0.9.1）。

- 届いた「フォルダの共有の誘い」を **［受け入れる］だけ**で、保存先（/storage/emulated/0/フォルダ名）を自動で決めます
- 向きも、パソコンのかよい窓に合わせて自動で選びます（v0.9）
- 📷 カメラの写真をボタン 1 つでパソコンに集める（v0.9）
- つながりたがっている機器を受け入れる
- つないでいる機器と、同期しているフォルダのようすを日本語で表示

同期そのものは Syncthing-Fork がします。かよい窓は Syncthing の REST API を呼ぶだけです。
はじめに 1 回だけ、Syncthing-Fork の「API キー」を貼り付けてください（アプリの中に調べ方があります）。

## 作り方（Ubuntu）

```
cd phone
sh build_apk.sh
```

`phone/dist/kayoimado-phone_0.9.1.apk` ができます。

**English:** A small Japanese front end for Syncthing-Fork on Android. Accept folder invitations with one tap (the path is filled in for you). Build with `sh build_apk.sh` (Flutter).

MIT License — 作者：飯田顕治（Kenji Iida）
