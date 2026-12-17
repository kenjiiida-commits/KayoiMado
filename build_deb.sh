#!/bin/sh
# かよい窓の DEB パッケージを作る
set -e
cd "$(dirname "$0")"
VER=$(python3 -c "import kayoimado; print(kayoimado.__version__)")
B=build/kayoimado_${VER}_all
rm -rf "$B"
mkdir -p "$B/DEBIAN" "$B/usr/lib/kayoimado" "$B/usr/bin" \
         "$B/usr/share/applications" "$B/usr/share/icons/hicolor/scalable/apps" \
         "$B/usr/share/doc/kayoimado"
cp -r kayoimado "$B/usr/lib/kayoimado/"
find "$B" -name __pycache__ -prune -exec rm -rf {} +
cat > "$B/usr/bin/kayoimado" <<'SH'
#!/bin/sh
export PYTHONPATH=/usr/lib/kayoimado
exec python3 -m kayoimado "$@"
SH
chmod 755 "$B/usr/bin/kayoimado"
cp packaging/kayoimado.desktop "$B/usr/share/applications/"
cp kayoimado/kayoimado.svg "$B/usr/share/icons/hicolor/scalable/apps/"
cp LICENSE "$B/usr/share/doc/kayoimado/copyright"
cat > "$B/DEBIAN/control" <<CTRL
Package: kayoimado
Version: ${VER}
Section: net
Priority: optional
Architecture: all
Depends: python3, python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets, syncthing
Recommends: python3-qrcode, libnotify-bin
Maintainer: Kenji Iida <kenjiiida-commits@users.noreply.github.com>
Homepage: https://github.com/kenjiiida-commits/KayoiMado
Description: Easy file sync between Ubuntu and Android phones
 KayoiMado (Kayoi-mado) is a friendly front end for Syncthing
 (Japanese and English user interface).
 It shows whether Syncthing is running, which phones are connected,
 and how far each folder has synced, in plain words. Made for people
 who gave up on Samba and just want files to move between their PC
 and their phones (and their family's phones).
 .
 It can start Syncthing and make it start automatically.
 .
 New in 0.2.0: when a phone asks to connect, or offers a folder (for
 example its camera folder), KayoiMado tells you in Japanese and lets
 you accept it with one click, choosing where to save it and the sync
 direction (both ways, receive only, send only). It can also show this
 PC's ID as a QR code so the phone can scan it, rename devices, create
 sync folders from templates (photos, study notes, music, DEB/APK,
 a folder shared with family), and change a folder's direction, who it
 is shared with, and whether deleted files go to a trash can (30 days).
 .
 New in 0.3.0: an Exchange tab. Drag and drop files to send them to
 a family member's phone through a shared folder, get a desktop
 notification when files arrive from a phone, and see everything that
 arrived in an inbox list (open it, show its folder, or copy it to a
 place outside the synced folders).
 .
 New in 0.4.0: Reception mode (easy registration). For 10 minutes,
 KayoiMado opens a small guide page on the home network only and shows
 its address as a QR code. Scanning it on the phone opens step-by-step
 instructions in Japanese (where to get Syncthing-Fork, a button to copy
 this PC's ID, and how to add the PC). Device requests that arrive from
 the home network during reception are accepted automatically, and the
 chosen folders are shared with the new phone right away.
 .
 New in 0.5.0: safety and comfort. See whether files you sent have
 actually reached each phone, with a notification when they arrive.
 Restore files from Syncthing's trash can (.stversions) with one click,
 find sync conflicts and choose which version to keep (the other goes
 to the desktop trash), pause and resume devices or folders, and remove
 a device when you replace a phone. KayoiMado now stays in the system
 tray when its window is closed, notifies you of new invitations, and
 can start automatically when you log in. Adds a folder template for
 distributing an Android app and its data files to several phones.
 .
 New in 0.5.1: stop syncing a folder (files stay on the PC and phones)
 and rename folders as shown in KayoiMado.
 .
 New in 0.6.0: a history of sent files with the time each phone got
 them, automatic cleanup that keeps only the newest N files per type
 (for distribution folders), a watched file that is copied into a
 folder whenever it changes (for example a freshly built APK), monthly
 photo organizing, opening received files with other Mado-series apps
 (Nagamemado, PYAMP, IreMado), a free disk space indicator, and a
 setting to sync only at home or also when away.
 .
 New in 0.6.1: a phone page (opened by scanning a QR code) that lists
 each shared folder with a recommended storage path on the phone and a
 copy button, so the path can be pasted into Syncthing-Fork.
 .
 New in 0.6.2: the phone page also lists common Android folders
 (camera, downloads, screenshots, pictures, documents, music) with copy
 buttons, for sharing a phone folder with the PC.
 .
 New in 0.7.0: back up and restore all settings (device identity,
 devices, folders) to one file, so a reinstalled Ubuntu keeps syncing
 without registering phones again (also kayoimado --export / --import).
 Reception mode now shows the phone its folders and paths right away.
 English user interface (automatic, or --lang en).
 .
 New in 0.9.1: "keep files even if the other side deletes them"
 (Syncthing ignoreDelete), on by default for phone photo folders, so you
 can free up phone space while travelling without losing the PC copy.
 .
 New in 0.9.0: the reception page offers KayoiMado for Android (the
 phone app) as a direct download from this PC, folder IDs carry a
 direction hint so the other side picks the right direction
 automatically, and the phone guide pages are available in English.
 .
 Includes a demo mode that shows sample data without Syncthing.
CTRL
cat > "$B/DEBIAN/postinst" <<'PI'
#!/bin/sh
set -e
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
command -v update-desktop-database >/dev/null && update-desktop-database -q || true
PI
chmod 755 "$B/DEBIAN/postinst"
# 中身の権限をそろえる（元のファイルが「自分だけ読める」でも、誰でも読めるようにする）
find "$B" -type d -exec chmod 755 {} +
find "$B" -type f -exec chmod 644 {} +
chmod 755 "$B/usr/bin/kayoimado" "$B/DEBIAN/postinst"
dpkg-deb --root-owner-group --build "$B" "build/kayoimado_${VER}_all.deb"
echo "できあがり: build/kayoimado_${VER}_all.deb"
