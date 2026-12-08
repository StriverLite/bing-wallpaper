"""业务控制器：编排下载、成像、历史与壁纸应用，UI 只与此层交互。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from .config import Config
from .core import autostart, bing, downloader
from .core.history import HistoryRepository
from .core.imaging import ImageBuilder
from .core.monitors import MonitorService
from .core.wallpaper import WallpaperService
from .i18n import tr
from .models import Monitor, WallpaperItem
from .tasks import TaskThread


# 必应每个地区每天只更新一张：切换成功后当天不再请求；
# 尚未切换时每 30 分钟只取一次元数据重试，避免高频请求。
DAILY_RETRY_MS = 30 * 60 * 1000
MIDNIGHT_CHECK_MINUTE = 5


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def _shift_date(value: str, days: int) -> str:
    moment = datetime.strptime(value, "%Y%m%d")
    return (moment + timedelta(days=days)).strftime("%Y%m%d")


def _days_between(later: str, earlier: str) -> int:
    return (
        datetime.strptime(later, "%Y%m%d") - datetime.strptime(earlier, "%Y%m%d")
    ).days


def _human_date(value: str) -> str:
    if len(value) == 8 and value.isdigit():
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return value or tr("status.unknown_date")


class FetchTask:
    """后台任务：取元数据、下载源图、按屏幕成像、写入历史。"""

    def __init__(
        self,
        config_snapshot: dict[str, Any],
        monitors: list[Monitor],
        history: HistoryRepository,
        force_download: bool = False,
        target_date: str = "",
    ):
        self.config = config_snapshot
        self.monitors = monitors
        self.history = history
        self.force_download = force_download
        self.target_date = target_date
        self.archive_dates: list[str] = []
        self.latest_bing_date = ""

    def __call__(self) -> WallpaperItem:
        market = str(self.config.get("market", "zh-CN"))
        night_mode = bool(self.config.get("night_mode", True))
        save_dir = Path(self.config["save_dir"]).expanduser()
        archive = bing.fetch_archive(market)
        today = _today()
        self.latest_bing_date = str(archive[0].get("date") or "")
        # 必应 startdate 比本地日期滞后一天；文件夹与展示统一按本地日期，
        # 用归档位置回推每一天，避免“今天的文件夹显示成昨天”。
        self.archive_dates = [
            _shift_date(today, -offset) for offset in range(len(archive))
        ]
        if self.target_date:
            offset = _days_between(today, self.target_date)
            if offset < 0 or offset >= len(archive):
                raise RuntimeError(
                    tr("error.archive_missing", date=self.target_date)
                )
            meta = archive[offset]
            date = self.target_date
        else:
            meta = archive[0]
            date = today
        directory = save_dir / date
        source = directory / "source.jpg"

        if (
            self.force_download
            or not source.exists()
            or source.stat().st_size < 20000
        ):
            downloader.download_first(bing.candidate_urls(meta["urlbase"]), source)

        builder = ImageBuilder(source)
        monitor_files: dict[str, dict[str, str]] = {}
        for monitor in self.monitors:
            monitor_files[monitor.name] = builder.build(
                monitor, directory, with_night=night_mode
            )

        item = WallpaperItem(
            date=date,
            title=meta["title"],
            copyright=meta["copyright"],
            copyrightlink=meta["copyrightlink"],
            market=market,
            bing_date=str(meta.get("date") or ""),
            source=str(source),
            directory=str(directory),
            monitors=monitor_files,
        )
        self.history.upsert(
            item,
            keep_days=int(self.config.get("keep_days", 30)),
            save_dir=save_dir,
        )
        return item


class RenderNightTask:
    """为指定历史条目补生成夜间版本，不联网、不改变当前日期。"""

    def __init__(
        self,
        item: WallpaperItem,
        history: HistoryRepository,
        monitors: list[Monitor],
        keep_days: int,
        save_dir: Path,
    ):
        self.item = item
        self.history = history
        self.monitors = monitors
        self.keep_days = keep_days
        self.save_dir = save_dir

    def __call__(self) -> WallpaperItem:
        source = Path(self.item.source)
        if not source.exists():
            raise RuntimeError(tr("error.source_missing"))
        builder = ImageBuilder(source)
        directory = Path(self.item.directory)
        files: dict[str, dict[str, str]] = {}
        for monitor in self.monitors:
            files[monitor.name] = builder.build(
                monitor, directory, with_night=True
            )
        self.item.monitors = files
        self.history.upsert(
            self.item, keep_days=self.keep_days, save_dir=self.save_dir
        )
        return self.item


class BingWallpaperController(QObject):
    item_changed = Signal(object)
    status_changed = Signal(str)
    notify_requested = Signal(str, bool)
    busy_changed = Signal(bool)
    navigation_changed = Signal(bool, bool)

    def __init__(
        self,
        config: Config,
        monitors: MonitorService,
        wallpaper: WallpaperService,
        history: HistoryRepository,
        parent=None,
    ):
        super().__init__(parent)
        self.config = config
        self.monitors = monitors
        self.wallpaper = wallpaper
        self.history = history
        self._current = history.current()
        self._thread: TaskThread | None = None
        self._busy = False

        self._theme_timer = QTimer(self)
        self._theme_timer.setInterval(15000)
        self._theme_timer.timeout.connect(self.wallpaper.poll_theme)
        self._theme_timer.start()

        self._daily_timer = QTimer(self)
        self._daily_timer.setInterval(DAILY_RETRY_MS)
        self._daily_timer.timeout.connect(self.check_daily)
        self._daily_timer.start()

        self._midnight_timer = QTimer(self)
        self._midnight_timer.setSingleShot(True)
        self._midnight_timer.timeout.connect(self._on_midnight)
        self._schedule_midnight()

        self.wallpaper.theme_changed.connect(self._on_theme_changed)
        self._refresh_status()

    # ---------- 生命周期 ----------
    def start(self, auto: bool = True) -> None:
        if self._current is None:
            self._current = self.history.current()
        if auto and bool(self.config.get("auto_daily", True)):
            self.check_daily(notify=False)
        elif self._current is not None and bool(self.config.get("active")):
            self._apply_item(self._current, notify=False)

    def shutdown(self) -> None:
        self._theme_timer.stop()
        self._daily_timer.stop()
        self._midnight_timer.stop()
        if self._thread is not None and self._thread.isRunning():
            self._thread.wait(3000)

    def _schedule_midnight(self) -> None:
        now = datetime.now()
        next_run = (now + timedelta(days=1)).replace(
            hour=0, minute=MIDNIGHT_CHECK_MINUTE, second=0, microsecond=0
        )
        delay = max(int((next_run - now).total_seconds() * 1000), 1000)
        self._midnight_timer.start(delay)

    def _on_midnight(self) -> None:
        self.check_daily(notify=True)
        self._schedule_midnight()

    def check_daily(self, notify: bool = True) -> None:
        """每天切换一次：已切换、用户手动浏览或必应未发布新图时都不请求。"""
        if not bool(self.config.get("auto_daily", True)):
            return
        if self._busy:
            return
        applied_today = str(self.config.get("last_applied_date", "")) == _today()
        pending = bool(self.config.get("pending_daily_refresh"))
        if applied_today and not pending:
            return
        if str(self.config.get("manual_hold_date", "")) == _today():
            return
        self.auto_update(notify=notify, daily_check=True)

    # ---------- 状态 ----------
    @property
    def current(self) -> WallpaperItem | None:
        return self._current

    @property
    def can_previous(self) -> bool:
        """已知日期中存在更早的一天。"""
        current = self._current
        if current is None:
            return False
        return any(date < current.date for date in self._known_dates())

    @property
    def can_next(self) -> bool:
        """已知日期中存在更新的一天。"""
        current = self._current
        if current is None:
            return False
        return any(date > current.date for date in self._known_dates())

    def _known_dates(self) -> set[str]:
        """历史记录与最近一次归档列表的并集，用于判断前后边界。"""
        dates = {item.date for item in self.history.items() if item.date}
        raw = str(self.config.get("archive_dates", ""))
        if raw:
            try:
                stored = json.loads(raw)
                if isinstance(stored, list):
                    dates.update(str(day) for day in stored if day)
            except ValueError:
                pass
        if self._current is not None and self._current.date:
            dates.add(self._current.date)
        return dates

    def _refresh_status(self) -> None:
        if self._current is None:
            self.status_changed.emit(tr("status.none"))
        else:
            title = self._current.title or tr("status.today")
            self.status_changed.emit(f"{_human_date(self._current.date)} · {title}")
        self.navigation_changed.emit(self.can_previous, self.can_next)

    def _notify(self, message: str, warning: bool = False) -> None:
        self.notify_requested.emit(message, warning)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.busy_changed.emit(busy)

    # ---------- 任务 ----------
    def _start_task(self, task, on_done, on_failed=None) -> None:
        if self._busy:
            return
        self._set_busy(True)
        thread = TaskThread(task, self)
        self._thread = thread

        def handle_done(result) -> None:
            self._set_busy(False)
            on_done(result)

        def handle_failed(message: str) -> None:
            self._set_busy(False)
            if on_failed is not None:
                on_failed(message)
            else:
                self._notify(tr("error.prefix", message=message), warning=True)

        def cleanup() -> None:
            if self._thread is thread:
                self._thread = None
            thread.deleteLater()

        thread.done.connect(handle_done)
        thread.failed.connect(handle_failed)
        thread.finished.connect(cleanup)
        thread.start()

    def change_now(self) -> None:
        self.auto_update(notify=True, force_apply=True)

    def auto_update(
        self,
        force_download: bool = False,
        force_apply: bool = False,
        notify: bool = True,
        daily_check: bool = False,
    ) -> None:
        monitors = self.monitors.list_enabled()
        if not monitors:
            self._notify(tr("error.no_monitors"), warning=True)
            return
        snapshot = dict(self.config.data)
        task = FetchTask(snapshot, monitors, self.history, force_download)
        self._start_task(
            task,
            lambda item: self._on_fetched(
                item,
                notify=notify,
                force_apply=force_apply,
                archive_dates=task.archive_dates,
                latest_bing_date=task.latest_bing_date,
                daily_check=daily_check,
            ),
        )

    def _on_fetched(
        self,
        item: WallpaperItem,
        notify: bool,
        force_apply: bool,
        archive_dates: list[str] | None = None,
        latest_bing_date: str = "",
        daily_check: bool = False,
    ) -> None:
        previous_api_date = str(self.config.get("last_api_date", ""))
        self.config.set("last_check_date", _today())
        self._remember_archive(archive_dates or [])

        if daily_check:
            applied_bing_date = str(self.config.get("last_bing_date", ""))
            if latest_bing_date and latest_bing_date == applied_bing_date:
                # 必应还没发布今天的新图，保留当前壁纸，等下一次重试
                self.config.save()
                return
            self.config.set("last_api_date", item.date)
            self.config.set("manual_hold_date", "")
            self.config.set("pending_daily_refresh", "")
            self.config.save()
            self._apply_item(item, notify=notify)
            return

        self.config.set("last_api_date", item.date)
        if item.date == _today():
            fresh = bool(latest_bing_date) and latest_bing_date != str(
                self.config.get("last_bing_date", "")
            )
            # 手动换到一张尚未更新的图时，保持轮询直到官方发布新图
            self.config.set("pending_daily_refresh", "" if fresh else "1")
        self.config.save()

        unchanged = (
            item.date == previous_api_date
            and self.config.get("last_applied_date") == item.date
        )
        if not unchanged or force_apply:
            self._apply_item(item, notify=notify)
        else:
            self._current = item
            self.item_changed.emit(item)
            self._refresh_status()

    # ---------- 应用 ----------
    def _apply_item(self, item: WallpaperItem, notify: bool) -> None:
        monitors = self.monitors.list_enabled()
        if not monitors:
            self._notify(tr("error.no_monitors"), warning=True)
            return

        if not self.config.get("original_wallpapers"):
            snapshot = self.wallpaper.capture(monitors)
            if snapshot:
                self.config.set("original_wallpapers", json.dumps(snapshot, ensure_ascii=False))
                self.config.save()

        dark = self.wallpaper.is_dark() and bool(self.config.get("night_mode", True))
        all_monitors = bool(self.config.get("all_monitors", True))
        primary = self.monitors.primary_name()
        mapping: dict[str, str] = {}
        for monitor in monitors:
            if not all_monitors and monitor.name != primary:
                continue
            files = item.monitors.get(monitor.name) or {}
            target = files.get("night" if dark else "day") or files.get("day") or item.source
            if target and Path(target).exists():
                mapping[monitor.name] = target
        if not mapping:
            self._notify(tr("error.missing_files"), warning=True)
            return

        try:
            self.wallpaper.apply(mapping)
        except Exception as exc:
            self._notify(tr("error.apply_failed", error=exc), warning=True)
            return

        self._current = item
        self.config.set("active", True)
        self.config.set("last_applied_date", item.date)
        if item.date == _today():
            # 记录今天实际应用的必应图片，用于判断官方是否已换新图
            if item.bing_date:
                self.config.set("last_bing_date", item.bing_date)
            self.config.set("manual_hold_date", "")
        self.config.save()
        self.history.set_current(item.date)
        self.item_changed.emit(item)
        self._refresh_status()

        if notify:
            title = item.title or tr("app.name")
            message = tr(
                "info.changed", date=_human_date(item.date), title=title
            )
            copyright_text = item.copyright.strip()
            if copyright_text:
                message += f"\n{copyright_text[:80]}"
            self._notify(message)

    def _on_theme_changed(self, _dark: bool) -> None:
        if not self.config.get("active") or not self.config.get("night_mode", True):
            return
        if self._current is not None:
            self._apply_item(self._current, notify=False)

    def _remember_archive(self, dates: list[str]) -> None:
        """缓存最近一次归档的日期列表，供前后边界判断，不额外发请求。"""
        cleaned = [date for date in dates if date]
        if cleaned:
            self.config.set("archive_dates", json.dumps(cleaned, ensure_ascii=False))

    # ---------- 历史切换 ----------
    def navigate(self, step: int) -> None:
        """step > 0 切到更早一张，step < 0 切到更新一张，边界外不动。"""
        if self._busy:
            return
        current = self._current
        if current is None:
            self._notify(tr("info.no_switch"), warning=True)
            return

        known = sorted(self._known_dates())
        if step > 0:
            candidates = [date for date in known if date < current.date]
            if not candidates:
                self._notify(tr("info.earliest"), warning=True)
                self._refresh_status()
                return
            target = candidates[-1]
        else:
            candidates = [date for date in known if date > current.date]
            if not candidates:
                self._notify(tr("info.latest"), warning=True)
                self._refresh_status()
                return
            target = candidates[0]

        if target != _today():
            # 用户主动看历史时当天不再自动跳回最新
            self.config.set("manual_hold_date", _today())
            self.config.save()

        for item in self.history.items():
            if item.date == target:
                self._apply_item(item, notify=True)
                return
        self._fetch_date(target)

    def _fetch_date(self, target: str) -> None:
        """历史里没有这一天时，按归档元数据补下载并应用。"""
        monitors = self.monitors.list_enabled()
        if not monitors:
            self._notify(tr("error.no_monitors"), warning=True)
            return
        task = FetchTask(
            dict(self.config.data), monitors, self.history, target_date=target
        )

        def handle(item: WallpaperItem) -> None:
            self._remember_archive(task.archive_dates)
            self.config.save()
            self._apply_item(item, notify=True)

        def handle_failed(_message: str) -> None:
            # 归档列表已滚动（跨天），清空缓存并重新拉取，避免反复失败
            self.config.set("archive_dates", "")
            self.config.save()
            self.auto_update(force_apply=False, notify=False)
            self._notify(tr("info.archive_refresh"), warning=True)

        self._start_task(task, handle, handle_failed)

    def apply_history_item(self, item: WallpaperItem) -> None:
        if not item.primary_file() or not Path(item.primary_file()).exists():
            self._notify(tr("error.file_deleted"), warning=True)
            return
        if item.date != _today():
            self.config.set("manual_hold_date", _today())
            self.config.save()
        self._apply_item(item, notify=True)

    def restore_original(self) -> None:
        snapshot_text = str(self.config.get("original_wallpapers", ""))
        if not snapshot_text:
            self._notify(tr("error.no_original"), warning=True)
            return
        try:
            snapshot = json.loads(snapshot_text)
            self.wallpaper.restore(snapshot)
        except Exception as exc:
            self._notify(tr("error.restore_failed", error=exc), warning=True)
            return
        self.config.set("active", False)
        self.config.set("last_applied_date", "")
        self.config.set("manual_hold_date", _today())
        self.config.save()
        self.history.set_current("")
        self._refresh_status()
        self._notify(tr("info.restored"))

    def delete_history_item(self, item: WallpaperItem) -> None:
        self.history.remove(item.date, self.config.save_dir)
        if self._current is not None and self._current.date == item.date:
            self._current = self.history.current()
        self.item_changed.emit(self._current)
        self._refresh_status()

    # ---------- 设置 ----------
    def save_settings(self, values: dict[str, Any]) -> None:
        autostart_enabled = bool(values.pop("autostart", autostart.is_enabled()))
        market_changed = values.get("market") != self.config.market
        auto_was_enabled = bool(self.config.get("auto_daily", True))
        night_changed = bool(values.get("night_mode")) != bool(self.config.get("night_mode"))
        monitors_changed = bool(values.get("all_monitors")) != bool(
            self.config.get("all_monitors")
        )

        self.config.update(values)
        if market_changed:
            self.config.set("archive_dates", "")
        self.config.save()
        autostart.set_enabled(autostart_enabled)

        if self._current is not None and bool(self.config.get("active")):
            night_enabled = bool(self.config.get("night_mode"))
            if night_changed and night_enabled:
                self._rebuild_night(self._current)
            elif night_changed or monitors_changed:
                self._apply_item(self._current, notify=False)

        if bool(self.config.get("auto_daily", True)) and (
            market_changed or not auto_was_enabled
        ):
            self.auto_update(
                force_download=market_changed,
                force_apply=market_changed,
                notify=False,
            )
        self._refresh_status()

    def _rebuild_night(self, item: WallpaperItem) -> None:
        """只为当前这张图补夜间版本，避免切回今天的最新壁纸。"""
        monitors = self.monitors.list_enabled()
        if not monitors:
            self._notify(tr("error.no_monitors"), warning=True)
            return
        task = RenderNightTask(
            item,
            self.history,
            monitors,
            int(self.config.get("keep_days", 30)),
            Path(self.config["save_dir"]).expanduser(),
        )
        self._start_task(task, lambda result: self._apply_item(result, notify=False))

    def set_autostart(self, enabled: bool) -> None:
        autostart.set_enabled(enabled)

    def mark_current_from_history(self) -> None:
        self._current = self.history.current()
        self.item_changed.emit(self._current)
        self._refresh_status()
