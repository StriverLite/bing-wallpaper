"""必应图片接口：只负责取元数据与候选下载地址。"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Any

from ..i18n import tr

API_URL = (
    "https://www.bing.com/HPImageArchive.aspx"
    "?format=js&idx={idx}&n={count}&mkt={market}"
)
# 必应归档一次最多提供 8 张（idx 0..7）；idx=7 会返回上一窗口，
# 合并两页可回溯约 15 天，供历史补下载使用。
MAX_ARCHIVE_INDEX = 7
ARCHIVE_PAGE_SIZE = MAX_ARCHIVE_INDEX + 1
ARCHIVE_WINDOWS = (0, MAX_ARCHIVE_INDEX)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def http_get(url: str, timeout: int = 20) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _parse_images(payload: bytes, market: str) -> list[dict[str, Any]]:
    data = json.loads(payload.decode("utf-8-sig"))
    images = data.get("images") or []
    if not images:
        raise RuntimeError(tr("error.no_images"))
    result = []
    for image in images:
        urlbase = image.get("urlbase")
        if not urlbase:
            continue
        result.append(
            {
                "date": str(image.get("startdate") or ""),
                "urlbase": str(urlbase),
                "title": str(image.get("title") or ""),
                "copyright": str(image.get("copyright") or ""),
                "copyrightlink": str(image.get("copyrightlink") or ""),
                "market": market,
            }
        )
    if not result:
        raise RuntimeError(tr("error.no_url"))
    return result


def fetch_archive(market: str, timeout: int = 20) -> list[dict[str, Any]]:
    """取回必应归档列表（最新在前），合并两个窗口以覆盖更多历史日期。

    第一页失败直接抛出，让上层进入网络重试；第二页失败则只用第一页，
    避免旧窗口的问题阻断当天壁纸更新。
    """
    pages: list[list[dict[str, Any]]] = []
    for idx in ARCHIVE_WINDOWS:
        try:
            payload = http_get(
                API_URL.format(idx=idx, count=ARCHIVE_PAGE_SIZE, market=market),
                timeout,
            )
            pages.append(_parse_images(payload, market))
        except Exception:
            if not pages:
                raise
            break
    return _merge_pages(pages)


def _merge_pages(
    pages: list[list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """按日期去重并保持从新到旧；分页不连续时退回第一页，避免日期错位。"""
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page in pages:
        for meta in page:
            date = str(meta.get("date") or "")
            if not date or date in seen:
                continue
            if merged and not _is_one_day_older(
                str(merged[-1].get("date") or ""), date
            ):
                return merged
            seen.add(date)
            merged.append(meta)
    return merged


def _is_one_day_older(newer: str, older: str) -> bool:
    try:
        newer_date = datetime.strptime(newer, "%Y%m%d")
        older_date = datetime.strptime(older, "%Y%m%d")
    except ValueError:
        return False
    return (newer_date - older_date).days == 1


def candidate_urls(urlbase: str) -> list[str]:
    """按画质从高到低返回候选地址，调用方逐个尝试。"""
    base = "https://www.bing.com" + urlbase
    return [base + "_UHD.jpg", base + "_1920x1080.jpg"]
