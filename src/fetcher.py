"""Lightweight, SSRF-safe HTTP fetcher with conditional GET (ETag / Last-Modified)."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .models import validate_public_url

MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MiB hard memory safety cap
USER_AGENT = "ApiChangelogBreakingMonitor/1.0 (+https://apify.com/store)"


@dataclass
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content_type: str
    etag: str | None
    last_modified: str | None
    body: str
    not_modified: bool = False


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, *, allow_private_urls: bool = False) -> None:
        super().__init__()
        self._allow_private_urls = allow_private_urls

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        validate_public_url(newurl, allow_private_urls=self._allow_private_urls)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_url(
    url: str,
    *,
    timeout_sec: int = 20,
    etag: str | None = None,
    last_modified: str | None = None,
    max_retries: int = 2,
    allow_private_urls: bool = False,
) -> FetchResult:
    """Fetch a public HTTP(S) resource safely with conditional GET and size limits."""
    safe_url = validate_public_url(url, allow_private_urls=allow_private_urls)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/xml, application/atom+xml, application/rss+xml, text/html;q=0.9, */*;q=0.5",
    }
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    opener = urllib.request.build_opener(
        _SafeRedirectHandler(allow_private_urls=allow_private_urls)
    )
    last_err: Exception | None = None

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(safe_url, headers=headers, method="GET")
        try:
            with opener.open(req, timeout=timeout_sec) as resp:
                status = int(getattr(resp, "status", 200))
                final_url = str(resp.geturl() or safe_url)
                ctype = str(resp.headers.get("Content-Type") or "")
                resp_etag = resp.headers.get("ETag")
                resp_lm = resp.headers.get("Last-Modified")

                chunks: list[bytes] = []
                total = 0
                while True:
                    block = resp.read(65536)
                    if not block:
                        break
                    total += len(block)
                    if total > MAX_RESPONSE_BYTES:
                        raise ValueError(
                            f"Response from {safe_url} exceeded safety cap ({MAX_RESPONSE_BYTES} bytes)."
                        )
                    chunks.append(block)
                raw = b"".join(chunks)
                charset = resp.headers.get_content_charset() or "utf-8"
                body = raw.decode(charset, errors="replace")
                return FetchResult(
                    url=safe_url,
                    final_url=final_url,
                    status_code=status,
                    content_type=ctype,
                    etag=resp_etag,
                    last_modified=resp_lm,
                    body=body,
                    not_modified=False,
                )
        except urllib.error.HTTPError as err:
            if err.code == 304:
                return FetchResult(
                    url=safe_url,
                    final_url=safe_url,
                    status_code=304,
                    content_type="",
                    etag=err.headers.get("ETag") if err.headers else etag,
                    last_modified=err.headers.get("Last-Modified") if err.headers else last_modified,
                    body="",
                    not_modified=True,
                )
            if err.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                last_err = err
                time.sleep(0.4 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            last_err = err
            if attempt < max_retries:
                time.sleep(0.4 * (attempt + 1))
                continue
            raise

    assert last_err is not None
    raise last_err
