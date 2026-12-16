"""Scraper for Datong Sports Center (https://www.dtsc-wdyg.com.tw/) headcount."""

from __future__ import annotations

import re
import ssl
import urllib.request
from dataclasses import dataclass

TARGET_URL = "https://www.dtsc-wdyg.com.tw/"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

GYM_PATTERN = re.compile(
    r'健身房\s*<div[^>]*class=["\']?notice["\']?[^>]*>\s*(\d+)\s*</div>\s*人\s*'
    r'(?:<span>\s*容留\s*(\d+)\s*人\s*</span>|/\s*(\d+)\s*人)',
    re.IGNORECASE,
)
POOL_PATTERN = re.compile(
    r'游泳池\s*<div[^>]*class=["\']?notice["\']?[^>]*>\s*(\d+)\s*</div>\s*人\s*'
    r'(?:<span>\s*容留\s*(\d+)\s*人\s*</span>|/\s*(\d+)\s*人)',
    re.IGNORECASE,
)


@dataclass(frozen=True)
class HeadcountSnapshot:
    gym_count: int
    gym_capacity: int
    pool_count: int
    pool_capacity: int


def parse_headcount_html(html: str) -> HeadcountSnapshot:
    """Extract gym and swimming pool headcount and capacity from page HTML."""
    gym_match = GYM_PATTERN.search(html)
    pool_match = POOL_PATTERN.search(html)

    if not gym_match or not pool_match:
        raise ValueError("Unable to locate gym or swimming pool headcount in HTML.")

    gym_count = int(gym_match.group(1))
    gym_capacity = int(gym_match.group(2) or gym_match.group(3))
    pool_count = int(pool_match.group(1))
    pool_capacity = int(pool_match.group(2) or pool_match.group(3))

    return HeadcountSnapshot(
        gym_count=gym_count,
        gym_capacity=gym_capacity,
        pool_count=pool_count,
        pool_capacity=pool_capacity,
    )


def fetch_headcount(url: str = TARGET_URL, timeout: int = 15) -> HeadcountSnapshot:
    """Fetch the target page and parse current gym and pool headcounts."""
    ctx = ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
        html = resp.read().decode("utf-8", errors="ignore")
    return parse_headcount_html(html)
