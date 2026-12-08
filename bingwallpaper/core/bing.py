"""必应图片接口：只负责取元数据与候选下载地址。"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from ..i18n import tr

API_URL = (
    "https://www.bing.com/HPImageArchive.aspx"
    "?format=js&idx={idx}&n={count}&mkt={market}"
)
# 必应归档一次最多提供 8 张（idx 0..7），idx 0 为最新一张
MAX_ARCHIVE_INDEX = 7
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
    """一次取回必应归档列表（最新在前），用于判断前后边界。"""
    payload = http_get(
        API_URL.format(idx=0, count=MAX_ARCHIVE_INDEX + 1, market=market), timeout
    )
    return _parse_images(payload, market)


def candidate_urls(urlbase: str) -> list[str]:
    """按画质从高到低返回候选地址，调用方逐个尝试。"""
    base = "https://www.bing.com" + urlbase
    return [base + "_UHD.jpg", base + "_1920x1080.jpg"]
