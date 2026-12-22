"""业务控制器：编排下载、成像、历史与壁纸应用，UI 只与此层交互。"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QNetworkInformation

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
# 网络失败后的快速重试：1、2、4、8、16、30 分钟，成功后恢复常规节奏。
NETWORK_RETRY_MS = 60 * 1000
NETWORK_RETRY_MAX_MS = DAILY_RETRY_MS
NETWORK_RECOVERY_DELAY_MS = 1500
# 开机时显示器往往比应用晚就绪；定期对比并重建当前壁纸。
MONITOR_POLL_MS = 10 * 1000
MONITOR_STARTUP_MS = 3000
MONITOR_RETRY_MS = 2000
# DDE 显示服务刚启动时可能短暂拒绝设置壁纸，失败后短暂重试。
APPLY_RETRY_MS = 5000
APPLY_RETRY_MAX = 6

LOGGER = logging.getLogger(__name__)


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

        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._on_retry)
        self._retry_delay = NETWORK_RETRY_MS
        self._retry_daily = True
        self._network = self._watch_network()

        self._apply_retry_timer = QTimer(self)
        self._apply_retry_timer.setSingleShot(True)
        self._apply_retry_timer.timeout.connect(self._retry_apply)
        self._apply_retry_count = 0
        self._pending_apply_item: WallpaperItem | None = None

        self._monitor_signature = self._monitor_state()
        self._monitor_timer = QTimer(self)
        self._monitor_timer.setInterval(MONITOR_POLL_MS)
        self._monitor_timer.timeout.connect(self._sync_monitors)
        self._monitor_timer.start()
        QTimer.singleShot(MONITOR_STARTUP_MS, self._sync_monitors)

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
        self._retry_timer.stop()
        self._apply_retry_timer.stop()
        self._monitor_timer.stop()
        self._midnight_timer.stop()
        if self._thread is not None and self._thread.isRunning():
            self._thread.wait(3000)

    # ---------- 网络恢复 ----------
    def _watch_network(self):
        """监听系统网络可达性；后端不可用时退回定时重试。"""
        try:
            if hasattr(QNetworkInformation, "loadDefaultBackend"):
                loaded = QNetworkInformation.loadDefaultBackend()
            else:  # 旧版 PySide6
                loaded = QNetworkInformation.load(
                    QNetworkInformation.Feature.Reachability
                )
            info = QNetworkInformation.instance()
            if not loaded or info is None:
                LOGGER.info("网络可达性监听不可用，使用定时重试")
                return None
            if not info.supports(QNetworkInformation.Feature.Reachability):
                LOGGER.info("网络可达性监听不支持 Reachability，使用定时重试")
                return None
        except Exception:
            LOGGER.info("网络可达性监听初始化失败，使用定时重试", exc_info=True)
            return None
        info.reachabilityChanged.connect(self._on_reachability_changed)
        LOGGER.info("网络可达性监听已启用: %s", info.reachability())
        return info

    def _on_reachability_changed(self, reachability) -> None:
        if reachability != QNetworkInformation.Reachability.Online:
            return
        # 刚恢复时系统可能还没完成路由/DNS，稍等再请求
        QTimer.singleShot(NETWORK_RECOVERY_DELAY_MS, self._on_network_online)

    def _on_network_online(self) -> None:
        if self._busy:
            QTimer.singleShot(NETWORK_RECOVERY_DELAY_MS, self._on_network_online)
            return
        had_retry = self._retry_timer.isActive()
        self._retry_timer.stop()
        self._retry_delay = NETWORK_RETRY_MS
        if str(self.config.get("manual_hold_date", "")) == _today():
            return
        if had_retry and not self._retry_daily:
            self.auto_update(notify=False, force_apply=True)
        else:
            self.check_daily(notify=False)

    def _schedule_retry(self, daily: bool) -> None:
        """请求失败后按指数退避重试，网络恢复后由可达性信号提前唤醒。"""
        if daily and not bool(self.config.get("auto_daily", True)):
            return
        if str(self.config.get("manual_hold_date", "")) == _today():
            return
        self._retry_daily = daily
        self._retry_timer.start(self._retry_delay)
        self._retry_delay = min(self._retry_delay * 2, NETWORK_RETRY_MAX_MS)

    def _on_retry(self) -> None:
        if self._busy:
            self._schedule_retry(self._retry_daily)
            return
        if str(self.config.get("manual_hold_date", "")) == _today():
            return
        if self._retry_daily:
            self.check_daily(notify=False)
        else:
            self.auto_update(notify=False, force_apply=True)

    def _reset_retry(self) -> None:
        self._retry_timer.stop()
        self._retry_delay = NETWORK_RETRY_MS

    # ---------- 显示器变化 ----------
    def _monitor_state(self) -> tuple[tuple[str, int, int], ...]:
        monitors = self.monitors.list_enabled()
        if not bool(self.config.get("all_monitors", True)):
            primary = self.monitors.primary_name()
            monitors = [m for m in monitors if m.name == primary] or monitors[:1]
        return tuple(
            (monitor.name, monitor.width, monitor.height)
            for monitor in monitors
        )

    def _current_covers(self, signature: tuple[tuple[str, int, int], ...]) -> bool:
        """当前壁纸是否已为签名中的每台显示器生成文件。"""
        if self._current is None:
            return True
        for name, _width, _height in signature:
            files = self._current.monitors.get(name) or {}
            if not any(path and Path(path).exists() for path in files.values()):
                return False
        return True

    def _sync_monitors(self) -> None:
        """开机或热插拔后，把当前壁纸补齐到所有显示器。"""
        if self._busy:
            QTimer.singleShot(MONITOR_RETRY_MS, self._sync_monitors)
            return
        signature = self._monitor_state()
        covered = self._current_covers(signature)
        if signature == self._monitor_signature and covered:
            return
        self._monitor_signature = signature
        if self._current is None or not bool(self.config.get("active")):
            return
        source = Path(self._current.source)
        if not self._current.source or not source.exists():
            return
        monitors = self.monitors.list_enabled()
        if not monitors:
            return
        LOGGER.info(
            "显示器配置或裁剪不匹配，重建当前壁纸: %s",
            ", ".join(f"{monitor.name} {monitor.width}x{monitor.height}" for monitor in monitors),
        )
        task = RenderNightTask(
            self._current,
            self.history,
            monitors,
            int(self.config.get("keep_days", 30)),
            self.config.save_dir,
        )

        def handle(result: WallpaperItem) -> None:
            self._apply_item(result, notify=False)

        def failed(message: str) -> None:
            # 允许下一轮轮询再次尝试
            self._monitor_signature = ()
            LOGGER.warning("按新显示器重建壁纸失败: %s", message)

        self._start_task(task, handle, failed)

    # ---------- 应用重试 ----------
    def _schedule_apply_retry(self) -> None:
        if self._apply_retry_count >= APPLY_RETRY_MAX:
            return
        self._apply_retry_timer.start(APPLY_RETRY_MS)

    def _retry_apply(self) -> None:
        if self._busy:
            QTimer.singleShot(APPLY_RETRY_MS, self._retry_apply)
            return
        item = self._pending_apply_item
        if item is None:
            return
        self._apply_retry_count += 1
        self._apply_item(item, notify=False, retry=True)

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
            if self._retry_daily:
                self._reset_retry()
            return
        if self._busy:
            return
        applied_today = str(self.config.get("last_applied_date", "")) == _today()
        pending = bool(self.config.get("pending_daily_refresh"))
        if applied_today and not pending:
            if self._retry_daily:
                self._reset_retry()
            return
        if str(self.config.get("manual_hold_date", "")) == _today():
            self._reset_retry()
            return
        self.auto_update(notify=notify, daily_check=True)

    # ---------- 状态 ----------
    @property
    def current(self) -> WallpaperItem | None:
        return self._current

    @property
    def can_previous(self) -> bool:
        """存在更早的可用日期（本地已有或仍在必应归档内）。"""
        current = self._current
        if current is None:
            return False
        oldest = self._oldest_usable_date()
        return bool(oldest) and current.date > oldest

    @property
    def can_next(self) -> bool:
        """还没到今天，就存在更新的一天。"""
        current = self._current
        if current is None:
            return False
        return current.date < _today()

    def _archive_dates(self) -> list[str]:
        raw = str(self.config.get("archive_dates", ""))
        if not raw:
            return []
        try:
            stored = json.loads(raw)
        except ValueError:
            return []
        if not isinstance(stored, list):
            return []
        return [str(day) for day in stored if day]

    def _known_dates(self) -> set[str]:
        """历史记录与最近一次归档列表的并集，用于判断前后边界。"""
        dates = {item.date for item in self.history.items() if item.date}
        dates.update(self._archive_dates())
        if self._current is not None and self._current.date:
            dates.add(self._current.date)
        return dates

    def _has_local_files(self, date: str) -> bool:
        for item in self.history.items():
            if item.date != date:
                continue
            for files in (item.monitors or {}).values():
                for path in files.values():
                    if path and Path(path).exists():
                        return True
            return bool(item.source) and Path(item.source).exists()
        return False

    def _is_downloadable(self, date: str) -> bool:
        """日期是否仍在必应归档窗口内（可补下载）。"""
        if not date or date > _today():
            return False
        if date == _today():
            return True
        archived = self._archive_dates()
        if archived:
            return min(archived) <= date <= max(archived)
        # 没有缓存时按两页归档的保守下限估计
        return date >= _shift_date(_today(), -2 * bing.MAX_ARCHIVE_INDEX)

    def _is_navigable(self, date: str) -> bool:
        return self._has_local_files(date) or self._is_downloadable(date)

    def _adjacent_usable(self, current: str, older: bool) -> str:
        """跳过本地缺失且已超出归档的日期，返回最近可用日期。"""
        dates = sorted(
            date
            for date in self._known_dates()
            if (date < current if older else date > current)
        )
        ordered = reversed(dates) if older else dates
        for date in ordered:
            if self._is_navigable(date):
                return date
        return ""

    def _oldest_usable_date(self) -> str:
        dates = [date for date in self._known_dates() if self._is_navigable(date)]
        return min(dates) if dates else ""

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

        def handle_failed(message: str) -> None:
            # 自动检查失败时不打扰用户；手动操作才提示
            if notify:
                self._notify(tr("error.prefix", message=message), warning=True)
            if daily_check:
                self._schedule_retry(daily=True)
            elif force_apply or force_download:
                self._schedule_retry(daily=False)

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
            handle_failed,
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
        self._reset_retry()
        previous_api_date = str(self.config.get("last_api_date", ""))
        self.config.set("last_check_date", _today())
        self._remember_archive(archive_dates or [])

        if daily_check:
            applied_bing_date = str(self.config.get("last_bing_date", ""))
            expected_bing_date = _shift_date(_today(), -1)
            if latest_bing_date and latest_bing_date == applied_bing_date:
                # 已经是当前能拿到的最新图：只有必应日期还没推进到本地昨天
                # 对应的那张时才需要继续轮询，否则当天检查到此为止。
                stale = latest_bing_date < expected_bing_date
                self.config.set(
                    "pending_daily_refresh", "1" if stale else ""
                )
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
            # 必应最新图是否已经推进到本地昨天对应的 startdate
            expected_bing_date = _shift_date(_today(), -1)
            fresh = bool(latest_bing_date) and latest_bing_date >= expected_bing_date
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
    def _apply_item(self, item: WallpaperItem, notify: bool, retry: bool = False) -> None:
        if not retry:
            self._apply_retry_count = 0
            self._apply_retry_timer.stop()
            self._pending_apply_item = None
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

        LOGGER.info("应用壁纸到显示器: %s", ", ".join(sorted(mapping)))
        self._pending_apply_item = item
        try:
            self.wallpaper.apply(mapping)
        except Exception as exc:
            self._notify(tr("error.apply_failed", error=exc), warning=True)
            self._schedule_apply_retry()
            return

        self._apply_retry_timer.stop()
        pending = self.wallpaper.mismatched(mapping)
        if pending:
            # DDE 有时对尚未就绪的显示器返回成功但并未生效
            LOGGER.warning(
                "壁纸未在这些显示器生效，稍后重试: %s", ", ".join(sorted(pending))
            )
            self._schedule_apply_retry()
        else:
            self._apply_retry_count = 0
            self._pending_apply_item = None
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
        self._reset_retry()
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

        today = _today()
        if step > 0:
            adjacent = _shift_date(current.date, -1)
            target = (
                adjacent
                if self._is_navigable(adjacent)
                else self._adjacent_usable(current.date, older=True)
            )
            if not target:
                self._notify(tr("info.earliest"), warning=True)
                self._refresh_status()
                return
        else:
            adjacent = _shift_date(current.date, 1)
            if adjacent > today:
                self._notify(tr("info.latest"), warning=True)
                self._refresh_status()
                return
            target = (
                adjacent
                if self._is_navigable(adjacent)
                else self._adjacent_usable(current.date, older=False)
            )
            if not target:
                self._notify(tr("info.latest"), warning=True)
                self._refresh_status()
                return

        if target != adjacent:
            self._notify(
                tr("info.skipped_unavailable", date=_human_date(adjacent)),
                warning=True,
            )

        if target != today:
            # 用户主动看历史时当天不再自动跳回最新
            self._reset_retry()
            self.config.set("manual_hold_date", today)
            self.config.save()

        for item in self.history.items():
            if item.date == target:
                if self._has_local_files(target):
                    self._apply_item(item, notify=True)
                else:
                    self._fetch_date(target)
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

        def handle_failed(message: str) -> None:
            self._notify(tr("error.prefix", message=message), warning=True)

        self._start_task(task, handle, handle_failed)

    def apply_history_item(self, item: WallpaperItem) -> None:
        available = bool(item.primary_file()) and Path(
            item.primary_file()
        ).exists()
        if not available:
            if self._is_downloadable(item.date):
                self._reset_retry()
                if item.date != _today():
                    self.config.set("manual_hold_date", _today())
                    self.config.save()
                self._fetch_date(item.date)
            else:
                self._notify(tr("error.file_deleted"), warning=True)
            return
        if item.date != _today():
            self._reset_retry()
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
        self._reset_retry()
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
            self.config.save_dir,
        )
        self._start_task(task, lambda result: self._apply_item(result, notify=False))

    def set_autostart(self, enabled: bool) -> None:
        autostart.set_enabled(enabled)

    def mark_current_from_history(self) -> None:
        self._current = self.history.current()
        self.item_changed.emit(self._current)
        self._refresh_status()
