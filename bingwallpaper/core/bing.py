"""必应图片接口：只负责取元数据与候选下载地址。"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

API_URL = "https://www.bing.com/HPImageArchive.aspx?format=js&idx=0&n=1&mkt={market}"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def http_get(url: str, timeout: int = 20) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_meta(market: str, timeout: int = 20) -> dict[str, Any]:
    payload = json.loads(http_get(API_URL.format(market=market), timeout).decode("utf-8-sig"))
    images = payload.get("images") or []
    if not images:
        raise RuntimeError("必应接口未返回图片信息")
    image = images[0]
    urlbase = image.get("urlbase")
    if not urlbase:
        raise RuntimeError("必应接口缺少图片地址")
    return {
        "date": str(image.get("startdate") or ""),
        "urlbase": str(urlbase),
        "title": str(image.get("title") or ""),
        "copyright": str(image.get("copyright") or ""),
        "copyrightlink": str(image.get("copyrightlink") or ""),
        "market": market,
    }


def candidate_urls(urlbase: str) -> list[str]:
    """按画质从高到低返回候选地址，调用方逐个尝试。"""
    base = "https://www.bing.com" + urlbase
    return [base + "_UHD.jpg", base + "_1920x1080.jpg"]
