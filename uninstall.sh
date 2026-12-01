#!/usr/bin/env bash
# 必应壁纸用户级卸载脚本：只删除安装文件，保留配置与已下载壁纸。
set -euo pipefail

APP_DIR="$HOME/.local/share/bing-wallpaper"
BIN_FILE="$HOME/.local/bin/bing-wallpaper"
DESKTOP_FILE="$HOME/.local/share/applications/bing-wallpaper.desktop"
ICON_FILE="$HOME/.local/share/icons/hicolor/scalable/apps/bing-wallpaper.svg"
AUTOSTART_FILE="$HOME/.config/autostart/bing-wallpaper.desktop"

rm -f "$BIN_FILE" "$DESKTOP_FILE" "$ICON_FILE" "$AUTOSTART_FILE"
rm -rf "$APP_DIR"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi

echo "已卸载必应壁纸。"
echo "配置保留在 ~/.config/bing-wallpaper，已下载壁纸保留在 ~/Pictures/BingWallpaper。"
echo "如需彻底清理，可手动删除上述两个目录。"
