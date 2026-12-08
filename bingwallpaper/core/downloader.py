"""图片下载：原子写入，优先 4K，失败回退 1080p。"""

from __future__ import annotations

from pathlib import Path

from . import bing
from ..i18n import tr


def download_first(urls: list[str], destination: Path, timeout: int = 60) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for url in urls:
        try:
            data = bing.http_get(url, timeout=timeout)
            if len(data) < 20000 or not data.startswith(b"\xff\xd8"):
                raise ValueError(tr("error.bad_image"))
            temporary = destination.with_suffix(destination.suffix + ".part")
            temporary.write_bytes(data)
            temporary.replace(destination)
            return
        except Exception as exc:  # 网络或格式异常时继续尝试下一候选
            last_error = exc
    raise RuntimeError(tr("error.download_failed", error=last_error))
