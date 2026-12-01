#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""必应壁纸（Deepin 25 用户级托盘应用）。

设计约束：
- 只写用户级 XDG 目录，不修改系统文件，不写 /usr；
- 壁纸切换统一走 DDE 的 org.deepin.dde.Appearance1 接口；
- 托盘使用 StatusNotifierItem，由 dde-shell 原生托管；
- 不注册 systemd / cron，开机自启由用户在设置里显式开启；
- 运行日志仅写 /tmp，避免占用用户目录。
"""

import json
import logging
import os
import sys
import threading
import urllib.request
from datetime import datetime
from pathlib import Path

import dbus
from PyQt5.QtCore import QSize, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices, QIcon, QPixmap
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QAction,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

APP_ID = "bing-wallpaper"
APP_NAME = "必应壁纸"
APP_VERSION = "1.0.0"

BASE_DIR = Path(__file__).resolve().parent
XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
CONFIG_DIR = XDG_CONFIG_HOME / APP_ID
DATA_DIR = XDG_DATA_HOME / APP_ID
CONFIG_FILE = CONFIG_DIR / "config.json"
HISTORY_FILE = DATA_DIR / "history.json"
AUTOSTART_FILE = XDG_CONFIG_HOME / "autostart" / f"{APP_ID}.desktop"
LOCK = threading.RLock()

MARKETS = [
    ("中国", "zh-CN"),
    ("美国", "en-US"),
    ("日本", "ja-JP"),
    ("英国", "en-GB"),
    ("德国", "de-DE"),
    ("法国", "fr-FR"),
    ("澳大利亚", "en-AU"),
    ("加拿大", "en-CA"),
    ("印度", "en-IN"),
]

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def _icon_path():
    for candidate in (BASE_DIR / "bing-wallpaper.svg", BASE_DIR / "assets" / "bing-wallpaper.svg"):
        if candidate.exists():
            return candidate
    return None


def _pictures_dir():
    """按 XDG 用户目录解析图片目录。"""
    user_dirs = XDG_CONFIG_HOME / "user-dirs.dirs"
    try:
        for line in user_dirs.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("XDG_PICTURES_DIR="):
                value = line.split("=", 1)[1].strip().strip('"')
                value = value.replace("$HOME", str(Path.home()))
                return Path(value)
    except OSError:
        pass
    return Path.home() / "Pictures"


def _default_config():
    return {
        "market": "zh-CN",
        "auto_daily": True,
        "all_monitors": True,
        "save_dir": str(_pictures_dir() / "BingWallpaper"),
        "keep_days": 30,
        "notify": True,
        "last_check_date": "",
        "last_applied_date": "",
        "last_api_date": "",
    }


def _local_date():
    return datetime.now().strftime("%Y%m%d")


def _human_date(value):
    if isinstance(value, str) and len(value) == 8 and value.isdigit():
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return str(value)


def _atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


class Config:
    def __init__(self):
        self.data = _default_config()
        self.load()

    def load(self):
        try:
            stored = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                self.data.update(stored)
        except (OSError, ValueError):
            pass

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        with LOCK:
            _atomic_write(CONFIG_FILE, json.dumps(self.data, ensure_ascii=False, indent=2))


def load_history():
    with LOCK:
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                data.setdefault("current", "")
                return data
        except (OSError, ValueError):
            pass
        return {"items": [], "current": ""}


def save_history(data):
    with LOCK:
        items = data.get("items", [])
        items.sort(key=lambda item: item.get("date", ""), reverse=True)
        data["items"] = items
        _atomic_write(HISTORY_FILE, json.dumps(data, ensure_ascii=False, indent=2))


def history_upsert(item, keep_days):
    with LOCK:
        data = load_history()
        items = [old for old in data["items"] if old.get("date") != item.get("date")]
        items.append(item)
        items.sort(key=lambda it: it.get("date", ""), reverse=True)
        keep = max(1, int(keep_days))
        removed = items[keep:]
        data["items"] = items[:keep]
        data["current"] = item.get("date", "")
        save_history(data)
        for old in removed:
            try:
                Path(old.get("file", "")).unlink()
            except OSError:
                pass
        return data


def history_set_current(date_value):
    with LOCK:
        data = load_history()
        data["current"] = date_value
        save_history(data)


def _http_get(url, timeout=20):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_today_meta(market):
    url = (
        "https://www.bing.com/HPImageArchive.aspx"
        f"?format=js&idx=0&n=1&mkt={market}"
    )
    raw = _http_get(url).decode("utf-8-sig")
    payload = json.loads(raw)
    images = payload.get("images") or []
    if not images:
        raise RuntimeError("必应接口未返回图片信息")
    image = images[0]
    if not image.get("urlbase"):
        raise RuntimeError("必应接口缺少图片地址")
    return {
        "date": image.get("startdate") or _local_date(),
        "urlbase": image["urlbase"],
        "title": image.get("title") or "",
        "copyright": image.get("copyright") or "",
        "copyrightlink": image.get("copyrightlink") or "",
        "market": market,
    }


def download_image(meta, destination):
    """优先下载 4K 图，失败时回退 1080p。"""
    candidates = [
        "https://www.bing.com" + meta["urlbase"] + "_UHD.jpg",
        "https://www.bing.com" + meta["urlbase"] + "_1920x1080.jpg",
    ]
    destination.parent.mkdir(parents=True, exist_ok=True)
    last_error = None
    for url in candidates:
        try:
            data = _http_get(url, timeout=60)
            if len(data) < 20000 or not data.startswith(b"\xff\xd8"):
                raise ValueError("图片数据不完整")
            tmp = destination.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(destination)
            return True
        except Exception as exc:  # 网络或格式错误均尝试下一个候选
            last_error = exc
    raise RuntimeError(f"壁纸下载失败：{last_error}")


def _display_properties(bus):
    return dbus.Interface(
        bus.get_object("org.deepin.dde.Display1", "/org/deepin/dde/Display1"),
        "org.freedesktop.DBus.Properties",
    )


def enabled_monitor_names():
    """返回已启用显示器的物理连接名，例如 DP-0、HDMI-0。"""
    try:
        bus = dbus.SessionBus()
        paths = _display_properties(bus).Get("org.deepin.dde.Display1", "Monitors")
        names = []
        for path in paths:
            props = dbus.Interface(
                bus.get_object("org.deepin.dde.Display1", str(path)),
                "org.freedesktop.DBus.Properties",
            )
            if bool(props.Get("org.deepin.dde.Display1.Monitor", "Enabled")):
                names.append(str(props.Get("org.deepin.dde.Display1.Monitor", "Name")))
        return names
    except Exception:
        return []


def primary_monitor_name():
    try:
        bus = dbus.SessionBus()
        return str(_display_properties(bus).Get("org.deepin.dde.Display1", "Primary"))
    except Exception:
        return ""


def _appearance_interface():
    bus = dbus.SessionBus()
    return dbus.Interface(
        bus.get_object("org.deepin.dde.Appearance1", "/org/deepin/dde/Appearance1"),
        "org.deepin.dde.Appearance1",
    )


def set_wallpaper(path, all_monitors=True):
    """按显示器连接名设置壁纸，避免逻辑名在 DDE 25 下不生效。"""
    uri = Path(path).resolve().as_uri()
    interface = _appearance_interface()
    targets = enabled_monitor_names() if all_monitors else [primary_monitor_name()]
    targets = [name for name in targets if name]
    if not targets:
        raise RuntimeError("未找到可用显示器")
    for name in targets:
        interface.SetMonitorBackground(name, uri)
    return uri


def capture_wallpapers():
    """记录各显示器当前壁纸，键为物理连接名。"""
    try:
        interface = _appearance_interface()
        snapshot = {}
        for name in enabled_monitor_names():
            try:
                snapshot[name] = str(
                    interface.GetCurrentWorkspaceBackgroundForMonitor(name)
                )
            except Exception:
                pass
        return json.dumps(snapshot, ensure_ascii=False) if snapshot else ""
    except Exception:
        return ""


def restore_wallpapers(snapshot):
    """按物理连接名快照恢复各显示器壁纸。"""
    mapping = json.loads(snapshot)
    interface = _appearance_interface()
    for name, uri in mapping.items():
        if "&&" in name or not uri:
            continue
        interface.SetMonitorBackground(name, uri)


class FetchTodayTask:
    def __init__(self, market, save_dir, keep_days, force=False):
        self.market = market
        self.save_dir = Path(save_dir)
        self.keep_days = keep_days
        self.force = force

    def __call__(self):
        meta = fetch_today_meta(self.market)
        destination = self.save_dir / f"BingWallpaper_{meta['date']}.jpg"
        downloaded = False
        if self.force or not destination.exists() or destination.stat().st_size < 20000:
            download_image(meta, destination)
            downloaded = True
        item = dict(meta)
        item["file"] = str(destination)
        item["downloaded"] = downloaded
        item["fetched_at"] = datetime.now().isoformat(timespec="seconds")
        history_upsert(item, self.keep_days)
        return item


class TaskThread(QThread):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, task, parent=None):
        super().__init__(parent)
        self.task = task

    def run(self):
        try:
            self.done.emit(self.task())
        except Exception as exc:
            logging.getLogger(APP_ID).exception("后台任务失败")
            self.failed.emit(str(exc))


def _make_thumbnail(pixmap, width=240, height=135):
    if pixmap.isNull():
        blank = QPixmap(width, height)
        blank.fill(Qt.darkGray)
        return blank
    scaled = pixmap.scaled(
        width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
    )
    x = max(0, (scaled.width() - width) // 2)
    y = max(0, (scaled.height() - height) // 2)
    return scaled.copy(x, y, width, height)


class SettingsDialog(QDialog):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setWindowTitle(f"{APP_NAME}设置")
        self.setWindowIcon(app.icon())
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.chk_auto = QCheckBox("每天自动更换壁纸")
        self.chk_auto.setChecked(bool(app.cfg.get("auto_daily")))
        form.addRow("自动更新", self.chk_auto)

        self.chk_autostart = QCheckBox("登录系统后自动运行")
        self.chk_autostart.setChecked(AUTOSTART_FILE.exists())
        form.addRow("开机启动", self.chk_autostart)

        self.chk_all_monitors = QCheckBox("同时应用到所有显示器")
        self.chk_all_monitors.setChecked(bool(app.cfg.get("all_monitors", True)))
        form.addRow("多显示器", self.chk_all_monitors)

        self.cmb_market = QComboBox()
        for label, code in MARKETS:
            self.cmb_market.addItem(label, code)
        current_market = app.cfg.get("market", "zh-CN")
        index = self.cmb_market.findData(current_market)
        if index >= 0:
            self.cmb_market.setCurrentIndex(index)
        form.addRow("图片来源地区", self.cmb_market)

        dir_row = QWidget()
        dir_layout = QHBoxLayout(dir_row)
        dir_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_dir = QLineEdit(str(app.cfg.get("save_dir", "")))
        self.edit_dir.setCursorPosition(0)
        self.edit_dir.setToolTip(str(app.cfg.get("save_dir", "")))
        btn_browse = QPushButton("浏览…")
        btn_browse.clicked.connect(self._choose_dir)
        dir_layout.addWidget(self.edit_dir)
        dir_layout.addWidget(btn_browse)
        form.addRow("壁纸保存位置", dir_row)

        self.spin_keep = QSpinBox()
        self.spin_keep.setRange(1, 365)
        self.spin_keep.setSuffix(" 张")
        self.spin_keep.setValue(int(app.cfg.get("keep_days", 30)))
        form.addRow("保留最近", self.spin_keep)

        self.chk_notify = QCheckBox("更换壁纸时显示通知")
        self.chk_notify.setChecked(bool(app.cfg.get("notify", True)))
        form.addRow("通知", self.chk_notify)

        layout.addLayout(form)

        hint = QLabel(
            "壁纸通过 DDE 系统接口设置，保存目录中的图片可直接在文件管理器查看。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(mid);")
        layout.addWidget(hint)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("确定")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _choose_dir(self):
        chosen = QFileDialog.getExistingDirectory(
            self, "选择壁纸保存位置", self.edit_dir.text() or str(Path.home())
        )
        if chosen:
            self.edit_dir.setText(chosen)

    def _on_accept(self):
        save_dir = self.edit_dir.text().strip()
        if not save_dir:
            QMessageBox.warning(self, APP_NAME, "请填写壁纸保存位置。")
            return
        path = Path(save_dir).expanduser()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, APP_NAME, f"无法创建保存目录：{exc}")
            return
        old_market = self.app.cfg.get("market", "zh-CN")
        self.app.cfg.set("auto_daily", self.chk_auto.isChecked())
        self.app.cfg.set("all_monitors", self.chk_all_monitors.isChecked())
        self.app.cfg.set("market", self.cmb_market.currentData())
        self.app.cfg.set("save_dir", str(path.resolve()))
        self.app.cfg.set("keep_days", self.spin_keep.value())
        self.app.cfg.set("notify", self.chk_notify.isChecked())
        self.app.cfg.save()
        self.app.sync_autostart(self.chk_autostart.isChecked())
        self.app.refresh_menu_state()
        market_changed = self.cmb_market.currentData() != old_market
        if self.chk_auto.isChecked() and (
            market_changed or self.app.cfg.get("last_check_date") != _local_date()
        ):
            self.app.auto_update(force_market=market_changed, force_apply=market_changed)
        self.accept()


class GalleryDialog(QDialog):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setWindowTitle(f"{APP_NAME}图库")
        self.setWindowIcon(app.icon())
        self.resize(820, 560)

        layout = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setIconSize(QSize(240, 135))
        self.list.setGridSize(QSize(268, 205))
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setSpacing(8)
        self.list.setWordWrap(True)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.itemDoubleClicked.connect(lambda _item: self._apply_selected())
        layout.addWidget(self.list, 1)

        self.status = QLabel("")
        layout.addWidget(self.status)

        row = QHBoxLayout()
        self.btn_apply = QPushButton("应用为壁纸")
        self.btn_delete = QPushButton("删除")
        self.btn_folder = QPushButton("打开文件夹")
        btn_close = QPushButton("关闭")
        self.btn_apply.clicked.connect(self._apply_selected)
        self.btn_delete.clicked.connect(self._delete_selected)
        self.btn_folder.clicked.connect(self._open_folder)
        btn_close.clicked.connect(self.close)
        row.addWidget(self.btn_apply)
        row.addWidget(self.btn_delete)
        row.addWidget(self.btn_folder)
        row.addStretch(1)
        row.addWidget(btn_close)
        layout.addLayout(row)

        self.refresh()

    def refresh(self):
        self.list.clear()
        data = load_history()
        for item in data["items"]:
            path = Path(item.get("file", ""))
            if not path.exists():
                continue
            pixmap = QPixmap(str(path))
            icon = QIcon(_make_thumbnail(pixmap))
            label = f"{_human_date(item.get('date'))}\n{item.get('title') or '必应壁纸'}"
            entry = QListWidgetItem(icon, label)
            entry.setData(Qt.UserRole, item)
            entry.setToolTip(item.get("copyright") or "")
            entry.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            self.list.addItem(entry)
        count = self.list.count()
        self.status.setText(f"共 {count} 张壁纸" if count else "暂无历史壁纸，请先更换一次壁纸。")
        self.btn_apply.setEnabled(count > 0)
        self.btn_delete.setEnabled(count > 0)

    def _selected_item(self):
        current = self.list.currentItem()
        if current is None:
            QMessageBox.information(self, APP_NAME, "请先选择一张壁纸。")
            return None
        return current.data(Qt.UserRole)

    def _apply_selected(self):
        item = self._selected_item()
        if item:
            self.app.apply_history_item(item, notify=True)

    def _delete_selected(self):
        item = self._selected_item()
        if not item:
            return
        answer = QMessageBox.question(
            self,
            APP_NAME,
            f"确定删除 {_human_date(item.get('date'))} 的壁纸吗？\n文件也会一并删除。",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            Path(item.get("file", "")).unlink()
        except OSError:
            pass
        with LOCK:
            data = load_history()
            data["items"] = [old for old in data["items"] if old.get("date") != item.get("date")]
            if data.get("current") == item.get("date"):
                data["current"] = data["items"][0]["date"] if data["items"] else ""
            save_history(data)
        self.refresh()
        self.app.refresh_menu_state()

    def _open_folder(self):
        folder = Path(self.app.cfg.get("save_dir", str(Path.home())))
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


class WallpaperApp:
    def __init__(self, application):
        self.app = application
        self.cfg = Config()
        legacy_snapshot = self.cfg.get("original_wallpapers", "")
        if legacy_snapshot and "&&" in legacy_snapshot:
            # 旧版本按逻辑显示器名记录，DDE 25 下不可用，直接作废待重新采集
            self.cfg.set("original_wallpapers", "")
            self.cfg.save()
        self.thread = None
        self.busy = False
        self.settings_dialog = None
        self.gallery_dialog = None

        self.tray = QSystemTrayIcon(self.icon(), self.app)
        self.tray.setToolTip(APP_NAME)
        self._build_menu()
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        self.timer = QTimer()
        self.timer.timeout.connect(self._on_tick)
        self.timer.start(60 * 60 * 1000)

        self.refresh_menu_state()
        QTimer.singleShot(1500, self._startup_check)

    # ---------- 基础 ----------
    def icon(self):
        path = _icon_path()
        return QIcon(str(path)) if path else QIcon.fromTheme("preferences-desktop-wallpaper")

    def _build_menu(self):
        menu = QMenu()
        self.act_title = QAction("正在获取今日壁纸…", menu)
        self.act_title.setEnabled(False)
        menu.addAction(self.act_title)
        menu.addSeparator()

        self.act_change = QAction("立即更换壁纸", menu)
        self.act_change.triggered.connect(self.change_now)
        menu.addAction(self.act_change)

        self.act_prev = QAction("上一张壁纸", menu)
        self.act_prev.triggered.connect(lambda: self.navigate(1))
        menu.addAction(self.act_prev)

        self.act_next = QAction("下一张壁纸", menu)
        self.act_next.triggered.connect(lambda: self.navigate(-1))
        menu.addAction(self.act_next)

        self.act_gallery = QAction("打开图库", menu)
        self.act_gallery.triggered.connect(self.open_gallery)
        menu.addAction(self.act_gallery)

        self.act_restore = QAction("恢复原壁纸", menu)
        self.act_restore.triggered.connect(self.restore_original_wallpapers)
        menu.addAction(self.act_restore)

        menu.addSeparator()
        self.act_autostart = QAction("开机自动启动", menu)
        self.act_autostart.setCheckable(True)
        self.act_autostart.setChecked(AUTOSTART_FILE.exists())
        self.act_autostart.triggered.connect(self._toggle_autostart)
        menu.addAction(self.act_autostart)

        self.act_settings = QAction("设置", menu)
        self.act_settings.triggered.connect(self.open_settings)
        menu.addAction(self.act_settings)

        menu.addSeparator()
        self.act_quit = QAction("退出", menu)
        self.act_quit.triggered.connect(self.quit)
        menu.addAction(self.act_quit)

        self.menu = menu
        self.tray.setContextMenu(menu)

    def refresh_menu_state(self):
        data = load_history()
        current = data.get("current")
        item = next((it for it in data["items"] if it.get("date") == current), None)
        if item:
            title = item.get("title") or "今日壁纸"
            self.act_title.setText(f"{_human_date(item.get('date'))} · {title}")
            self.tray.setToolTip(f"{APP_NAME} · {title}")
        else:
            self.act_title.setText("尚未下载壁纸")
        has_items = bool(data["items"])
        self.act_prev.setEnabled(has_items and not self.busy)
        self.act_next.setEnabled(has_items and not self.busy)
        self.act_change.setEnabled(not self.busy)
        self.act_restore.setEnabled(bool(self.cfg.get("original_wallpapers")))
        self.act_autostart.setChecked(AUTOSTART_FILE.exists())

    # ---------- 托盘交互 ----------
    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.open_gallery()

    def _set_busy(self, busy):
        self.busy = busy
        self.refresh_menu_state()

    def _notify(self, message, warning=False):
        if not self.cfg.get("notify", True) and not warning:
            return
        icon = QSystemTrayIcon.Warning if warning else QSystemTrayIcon.Information
        self.tray.showMessage(APP_NAME, message, icon, 6000)

    # ---------- 任务调度 ----------
    def _start_task(self, task, on_done):
        if self.busy:
            return
        self._set_busy(True)
        thread = TaskThread(task, self.app)
        self.thread = thread

        def handle_done(item):
            self._set_busy(False)
            on_done(item)

        def handle_failed(message):
            self._set_busy(False)
            logging.getLogger(APP_ID).error("任务失败: %s", message)
            self._notify(f"操作失败：{message}", warning=True)

        thread.done.connect(handle_done)
        thread.failed.connect(handle_failed)

        def cleanup():
            if self.thread is thread:
                self.thread = None
            thread.deleteLater()

        thread.finished.connect(cleanup)
        thread.start()

    def _apply_item(self, item, notify=True):
        snapshot = self.cfg.get("original_wallpapers", "")
        if not snapshot or "&&" in snapshot:
            snapshot = capture_wallpapers()
            if snapshot:
                self.cfg.set("original_wallpapers", snapshot)
                self.cfg.save()
        try:
            set_wallpaper(item["file"], self.cfg.get("all_monitors", True))
        except Exception as exc:
            logging.getLogger(APP_ID).exception("设置壁纸失败")
            self._notify(f"设置壁纸失败：{exc}", warning=True)
            return False
        self.cfg.set("last_applied_date", item.get("date", ""))
        self.cfg.save()
        history_set_current(item.get("date", ""))
        self.refresh_menu_state()
        if notify:
            title = item.get("title") or "必应壁纸"
            copyright_text = (item.get("copyright") or "").strip()
            message = f"已更换为 {_human_date(item.get('date'))} 壁纸\n{title}"
            if copyright_text:
                message += f"\n{copyright_text[:80]}"
            self._notify(message)
        return True

    def _after_fetch(self, item, manual=False, notify=True, force_apply=False):
        previous_api_date = self.cfg.get("last_api_date", "")
        self.cfg.set("last_check_date", _local_date())
        self.cfg.set("last_api_date", item.get("date", ""))
        self.cfg.save()
        unchanged = (
            item.get("date") == previous_api_date
            and self.cfg.get("last_applied_date") == item.get("date")
        )
        if not manual and not force_apply and unchanged:
            return
        self._apply_item(item, notify=notify)

    def change_now(self):
        task = FetchTodayTask(
            self.cfg.get("market", "zh-CN"),
            self.cfg.get("save_dir"),
            self.cfg.get("keep_days", 30),
            force=False,
        )
        self._start_task(task, lambda item: self._after_fetch(item, manual=True))

    def auto_update(self, force_market=False, force_apply=False, notify=True):
        task = FetchTodayTask(
            self.cfg.get("market", "zh-CN"),
            self.cfg.get("save_dir"),
            self.cfg.get("keep_days", 30),
            force=force_market,
        )
        self._start_task(
            task,
            lambda item: self._after_fetch(
                item, notify=notify, force_apply=force_apply
            ),
        )

    def _startup_check(self):
        if "--no-auto" in sys.argv:
            return
        if not self.cfg.get("auto_daily", True):
            return
        self.auto_update(force_apply=True, notify=False)

    def _on_tick(self):
        if "--no-auto" in sys.argv:
            return
        if self.busy or not self.cfg.get("auto_daily", True):
            return
        self.auto_update()

    def apply_history_item(self, item, notify=True):
        if not Path(item.get("file", "")).exists():
            QMessageBox.warning(None, APP_NAME, "这张壁纸文件已被删除。")
            return
        self._apply_item(item, notify=notify)

    def navigate(self, step):
        data = load_history()
        items = data["items"]
        if not items:
            self._notify("暂无可切换的历史壁纸", warning=True)
            return
        current = data.get("current")
        index = next((i for i, it in enumerate(items) if it.get("date") == current), 0)
        index = (index + step) % len(items)
        self._apply_item(items[index], notify=True)

    def restore_original_wallpapers(self):
        snapshot = self.cfg.get("original_wallpapers", "")
        if not snapshot:
            self._notify("没有可恢复的原壁纸记录", warning=True)
            return
        try:
            restore_wallpapers(snapshot)
        except Exception as exc:
            logging.getLogger(APP_ID).exception("恢复原壁纸失败")
            self._notify(f"恢复原壁纸失败：{exc}", warning=True)
            return
        self.cfg.set("last_applied_date", "")
        self.cfg.save()
        history_set_current("")
        self.refresh_menu_state()
        self._notify("已恢复更换必应壁纸前的原壁纸")

    # ---------- 自启 ----------
    def sync_autostart(self, enabled):
        if enabled:
            AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
            script = Path(__file__).resolve()
            content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                f"Name={APP_NAME}\n"
                "Comment=每天自动下载并更换必应壁纸\n"
                f'Exec={sys.executable} "{script}" --autostart\n'
                "Icon=bing-wallpaper\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n"
            )
            _atomic_write(AUTOSTART_FILE, content)
        else:
            try:
                AUTOSTART_FILE.unlink()
            except OSError:
                pass
        self.act_autostart.setChecked(AUTOSTART_FILE.exists())

    def _toggle_autostart(self, checked):
        self.sync_autostart(checked)

    # ---------- 窗口 ----------
    def open_settings(self):
        if self.settings_dialog is not None and self.settings_dialog.isVisible():
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()
            return
        self.settings_dialog = SettingsDialog(self)
        self.settings_dialog.setAttribute(Qt.WA_DeleteOnClose)
        self.settings_dialog.destroyed.connect(lambda: setattr(self, "settings_dialog", None))
        self.settings_dialog.show()
        self.settings_dialog.raise_()

    def open_gallery(self):
        if self.gallery_dialog is not None and self.gallery_dialog.isVisible():
            self.gallery_dialog.refresh()
            self.gallery_dialog.raise_()
            self.gallery_dialog.activateWindow()
            return
        self.gallery_dialog = GalleryDialog(self)
        self.gallery_dialog.setAttribute(Qt.WA_DeleteOnClose)
        self.gallery_dialog.destroyed.connect(lambda: setattr(self, "gallery_dialog", None))
        self.gallery_dialog.show()
        self.gallery_dialog.raise_()

    def quit(self):
        self.tray.hide()
        if self.thread is not None and self.thread.isRunning():
            self.thread.wait(3000)
        self.app.quit()


def _single_instance_name():
    return f"{APP_ID}-{os.getuid()}"


def _notify_running_instance(name, message):
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(300):
        return False
    socket.write(message.encode("utf-8"))
    socket.waitForBytesWritten(500)
    socket.disconnectFromServer()
    return True


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler("/tmp/bing-wallpaper.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

    application = QApplication(sys.argv)
    application.setApplicationName(APP_ID)
    application.setApplicationDisplayName(APP_NAME)
    application.setApplicationVersion(APP_VERSION)
    application.setQuitOnLastWindowClosed(False)

    socket_name = _single_instance_name()
    message = "gallery" if "--gallery" in sys.argv else "settings"
    if _notify_running_instance(socket_name, message):
        return 0

    server = QLocalServer(application)
    QLocalServer.removeServer(socket_name)
    server.listen(socket_name)

    app = WallpaperApp(application)
    application._wallpaper_app = app  # 防止被垃圾回收

    def on_new_connection():
        while server.hasPendingConnections():
            connection = server.nextPendingConnection()
            connection.waitForReadyRead(200)
            payload = bytes(connection.readAll())
            if b"gallery" in payload:
                app.open_gallery()
            else:
                app.open_settings()
            connection.disconnectFromServer()

    server.newConnection.connect(on_new_connection)

    if not QSystemTrayIcon.isSystemTrayAvailable():
        logging.getLogger(APP_ID).warning("当前桌面未提供系统托盘")

    return application.exec_()


if __name__ == "__main__":
    sys.exit(main())
