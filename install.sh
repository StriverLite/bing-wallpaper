#!/usr/bin/env bash
# 必应壁纸用户级安装脚本：全部文件落在 ~/.local，不触碰系统目录。
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/share/bing-wallpaper"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

mkdir -p "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR"

install -m 0755 "$SRC_DIR/bing_wallpaper.py" "$APP_DIR/bing_wallpaper.py"
install -m 0644 "$SRC_DIR/assets/bing-wallpaper.svg" "$APP_DIR/bing-wallpaper.svg"
install -m 0644 "$SRC_DIR/assets/bing-wallpaper.svg" "$ICON_DIR/bing-wallpaper.svg"

cat > "$BIN_DIR/bing-wallpaper" <<EOF
#!/usr/bin/env bash
exec /usr/bin/python3 "$APP_DIR/bing_wallpaper.py" "\$@"
EOF
chmod 0755 "$BIN_DIR/bing-wallpaper"

cat > "$DESKTOP_DIR/bing-wallpaper.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=必应壁纸
Name[en_US]=Bing Wallpaper
Comment=每天自动下载并更换必应壁纸
Exec=$BIN_DIR/bing-wallpaper
Icon=bing-wallpaper
Terminal=false
Categories=Utility;
StartupNotify=false
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
fi

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

echo "安装完成："
echo "  程序目录: $APP_DIR"
echo "  启动命令: $BIN_DIR/bing-wallpaper"
echo "  桌面入口: $DESKTOP_DIR/bing-wallpaper.desktop"
echo "首次启动后可右键托盘图标进行设置；开机自启默认关闭，请在设置中自行开启。"
