#!/usr/bin/env bash
# 将 Nuitka standalone 产物封装为 Deepin 25 可管理的 deb。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APPID="com.striverlite.bingwallpaper"
VERSION="$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' "$ROOT/bingwallpaper/constants.py" | head -1)"
DIST="$ROOT/.build/nuitka/main.dist"
STAGE="$ROOT/packaging/root"
OUT="$ROOT/dist"
FCITX_PLUGIN="/usr/lib/x86_64-linux-gnu/qt6/plugins/platforminputcontexts/libfcitx5platforminputcontextplugin.so"

if [[ ! -x "$DIST/bingwallpaper" ]]; then
    echo "未找到 Nuitka 产物：$DIST/bingwallpaper"
    echo "请先执行：.build/venv/bin/python -m nuitka --standalone --enable-plugins=pyside6 --include-qt-plugins=networkinformation --include-package=bingwallpaper --include-package=dbus_next --include-data-dir=bingwallpaper/locale=locale --nofollow-import-to=tkinter,PyQt5,PySide2 --output-dir=.build/nuitka --output-filename=bingwallpaper main.py"
    exit 1
fi

rm -rf "$STAGE"
mkdir -p "$STAGE/opt/apps/$APPID/files"
mkdir -p "$STAGE/usr/bin"
mkdir -p "$STAGE/usr/share/applications"
mkdir -p "$STAGE/usr/share/icons/hicolor/scalable/apps"
mkdir -p "$STAGE/DEBIAN"
mkdir -p "$OUT"

cp -a "$DIST/." "$STAGE/opt/apps/$APPID/files/"

# 输入法：Qt6 的 fcitx5 前端插件必须与打包的 Qt 同版本加载
QT_PLUGINS_DIR="$(find "$STAGE/opt/apps/$APPID/files" -type d -name qt-plugins -print -quit || true)"
if [[ -z "$QT_PLUGINS_DIR" ]]; then
    QT_PLUGINS_DIR="$(find "$STAGE/opt/apps/$APPID/files" -type d -path '*/PySide6/Qt/plugins' -print -quit || true)"
fi
if [[ -n "$QT_PLUGINS_DIR" && -f "$FCITX_PLUGIN" ]]; then
    mkdir -p "$QT_PLUGINS_DIR/platforminputcontexts"
    install -m 0755 "$FCITX_PLUGIN" "$QT_PLUGINS_DIR/platforminputcontexts/"
fi

cat > "$STAGE/usr/bin/bingwallpaper" <<'EOF'
#!/bin/sh
APP_DIR=/opt/apps/com.striverlite.bingwallpaper/files
export QT_IM_MODULE="${QT_IM_MODULE:-fcitx}"
export XMODIFIERS="${XMODIFIERS:-@im=fcitx}"
export LD_LIBRARY_PATH="$APP_DIR:$APP_DIR/PySide6/Qt/lib:${LD_LIBRARY_PATH:-}"
exec "$APP_DIR/bingwallpaper" "$@"
EOF
chmod 0755 "$STAGE/usr/bin/bingwallpaper"

install -m 0644 "$ROOT/packaging/bingwallpaper.desktop" "$STAGE/usr/share/applications/$APPID.desktop"
install -m 0644 "$ROOT/assets/bing-wallpaper.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/$APPID.svg"
install -m 0644 "$ROOT/assets/bing-wallpaper.svg" "$STAGE/opt/apps/$APPID/icon.svg"

cat > "$STAGE/opt/apps/$APPID/info" <<EOF
{
    "appid": "$APPID",
    "name": "必应壁纸",
    "version": "$VERSION",
    "arch": ["amd64"]
}
EOF

SIZE="$(du -sk "$STAGE" | awk '{print $1}')"
cat > "$STAGE/DEBIAN/control" <<EOF
Package: $APPID
Version: $VERSION
Section: utils
Priority: optional
Architecture: amd64
Maintainer: Striver Lite <striverlite@foxmail.com>
Installed-Size: $SIZE
Depends: libc6, libgl1, libegl1, libxkbcommon0, libxkbcommon-x11-0, libfontconfig1, libfreetype6, libdbus-1-3, libx11-6, libxext6, libxrender1, libxi6, libsm6, libice6, libxcb1, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-render-util0, libxcb-shape0, libxcb-xkb1, libglib2.0-0, libzstd1
Recommends: fcitx5-frontend-qt6, dde-qt6integration
Description: Bing daily wallpaper with per-monitor cropping
 Downloads the daily Bing wallpaper, crops it to each monitor's native
 resolution, generates a night variant, and switches automatically with
 the Deepin dark theme.
EOF

cat > "$STAGE/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
gtk-update-icon-cache -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
EOF

cat > "$STAGE/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
exit 0
EOF

cat > "$STAGE/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
gtk-update-icon-cache -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
exit 0
EOF

chmod 0755 "$STAGE/DEBIAN/postinst" "$STAGE/DEBIAN/prerm" "$STAGE/DEBIAN/postrm"

DEB="$OUT/${APPID}_${VERSION}_amd64.deb"
fakeroot dpkg-deb --build --root-owner-group "$STAGE" "$DEB"
echo "已生成：$DEB"
