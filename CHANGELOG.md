# 更新日志

版本号遵循语义化版本（SemVer 2.0.0）：`MAJOR.MINOR.PATCH`。
不兼容的接口或行为变更升 MAJOR，向下兼容的新功能升 MINOR，缺陷修复升 PATCH。
版本号唯一来源是 `bingwallpaper/constants.py` 的 `APP_VERSION`，打包脚本从该处读取；
发布时同步打附注标签 `vX.Y.Z`。

## 2.1.0 - 2026-12-01

### 新增
- 托盘「上一张壁纸」「下一张壁纸」按历史记录双向切换，历史不足时按天补齐必应归档。
- 到达边界自动置灰：已是必应归档最早一天时「上一张」禁用，已是当天最新一张时「下一张」禁用。

### 修复
- 只有一张壁纸时点击切换会循环回同一张、界面看似无响应。

## 2.0.0 - 2026-11-30

### 新增
- 基于 PySide6 的分层实现：core 服务、控制器与 UI 解耦，UI 只通过信号与控制器交互。
- 按显示器物理连接名设置壁纸，并按各自原生分辨率裁剪图片。
- 本地生成夜间版本，跟随系统深色主题自动切换。
- dbus-next 自实现 StatusNotifierItem + DBusMenu 托盘，适配 dde-shell。
- Nuitka standalone 构建并打包为 Deepin 规范的 deb（`/opt/apps/com.striverlite.bingwallpaper`）。
- 随包携带 fcitx5 Qt6 输入法插件，恢复设置窗口中文输入。

### 变更
- 应用 ID 与维护者改为 `com.striverlite.bingwallpaper` / Striver Lite。

## 1.0.0 - 2026-11-30

### 新增
- 单文件 PyQt5 版本：每日必应壁纸下载、托盘菜单、设置与历史图库。
- 用户级安装脚本 `install.sh` / `uninstall.sh`，全部文件位于 `~/.local`。
