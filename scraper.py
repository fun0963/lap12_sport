"""Scraper for Datong Sports Center (https://www.dtsc-wdyg.com.tw/) headcount."""

from __future__ import annotations

import html as html_lib
import re
import ssl
import time
import urllib.request
from dataclasses import dataclass

TARGET_URL = "https://www.dtsc-wdyg.com.tw/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_GYM_CAPACITY = 80
DEFAULT_POOL_CAPACITY = 250


def _facility_pattern(name: str) -> re.Pattern[str]:
    # e.g. 健身房<div class="notice">21</div>人 <span>容留80人</span>
    #  or  健身房<div class="notice">21</div>人/80人
    return re.compile(
        name
        + r"\s*<div[^>]*class=[\"']?[^\"'>]*notice[^\"'>]*[\"']?[^>]*>\s*([\d,]+)\s*</div>"
        + r"(?:\s*人)?\s*(?:<span>\s*容留\s*([\d,]+)\s*人\s*</span>|/\s*([\d,]+)\s*人)?",
        re.IGNORECASE,
    )


GYM_PATTERN = _facility_pattern("健身房")
POOL_PATTERN = _facility_pattern("游泳池")


class ParseError(ValueError):
    """Raised when headcount cannot be found; carries a page snippet for diagnosis."""

    def __init__(self, message: str, snippet: str = "") -> None:
        super().__init__(message)
        self.snippet = snippet


@dataclass(frozen=True)
class HeadcountSnapshot:
    gym_count: int
    gym_capacity: int
    pool_count: int
    pool_capacity: int


def _to_int(value: str | None, default: int) -> int:
    if not value:
        return default
    return int(value.replace(",", ""))


def _diagnostic_snippet(page: str) -> str:
    title = re.search(r"<title>(.*?)</title>", page, re.S | re.I)
    parts = [f"length={len(page)}", f"title={title.group(1).strip()[:80] if title else None}"]
    for key in ("pcount", "健身房", "游泳池"):
        idx = page.find(key)
        if idx >= 0:
            frag = re.sub(r"\s+", " ", page[max(0, idx - 80): idx + 220])
            parts.append(f"[{key}] {frag}")
            break
    else:
        parts.append("head=" + re.sub(r"\s+", " ", page[:300]))
    return " | ".join(parts)


def parse_headcount_html(page: str) -> HeadcountSnapshot:
    """Extract gym and swimming pool headcount and capacity from page HTML."""
    text = html_lib.unescape(page).replace("\xa0", " ")
    gym_match = GYM_PATTERN.search(text)
    pool_match = POOL_PATTERN.search(text)

    if not gym_match or not pool_match:
        raise ParseError(
            "Unable to locate gym or swimming pool headcount in HTML.",
            _diagnostic_snippet(text),
        )

    return HeadcountSnapshot(
        gym_count=_to_int(gym_match.group(1), 0),
        gym_capacity=_to_int(gym_match.group(2) or gym_match.group(3), DEFAULT_GYM_CAPACITY),
        pool_count=_to_int(pool_match.group(1), 0),
        pool_capacity=_to_int(pool_match.group(2) or pool_match.group(3), DEFAULT_POOL_CAPACITY),
    )


def fetch_html(url: str = TARGET_URL, timeout: int = 20) -> str:
    ctx = ssl.create_default_context()
    sep = "&" if "?" in url else "?"
    req = urllib.request.Request(
        f"{url}{sep}_={int(time.time())}",  # cache-buster
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.6",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
    )
    with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def fetch_headcount(url: str = TARGET_URL, timeout: int = 20) -> HeadcountSnapshot:
    """Fetch the target page and parse current gym and pool headcounts."""
    return parse_headcount_html(fetch_html(url, timeout))
