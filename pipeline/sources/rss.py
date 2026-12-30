"""언론사 공식 RSS: 한국어 기사 제목과 링크.

RSS는 개인의 비상업적 이용에 허용된 것이라 이 앱도 비밀번호로 잠가 혼자만 본다.
네이버 검색 API는 2026년 9월부터 검색 결과를 AI로 판정하는 것을 금지해서 쓰지 않는다.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from ..http import SourceError, fetch

KST = ZoneInfo("Asia/Seoul")
DC_DATE = "{http://purl.org/dc/elements/1.1/}date"


def clean(text: str) -> str:
    """특수문자가 두 번 감싸여 오는 피드가 있어 두 번 푼다."""
    return re.sub(r"\s+", " ", html.unescape(html.unescape(text))).strip()


def published(text: str) -> datetime | None:
    """언론사마다 날짜 모양이 다르다. 시간대가 없으면 한국 시간이다."""
    text = text.strip()
    try:
        at = datetime.fromisoformat(text)
    except ValueError:
        try:
            at = parsedate_to_datetime(text.replace(",", ", "))
        except ValueError:
            return None
    return at if at.tzinfo else at.replace(tzinfo=KST)


def parse(content: bytes, press: str) -> list[dict]:
    out = []
    for item in ET.fromstring(content).iter("item"):
        title = clean(item.findtext("title") or "")
        url = (item.findtext("link") or "").strip()
        at = published(item.findtext("pubDate") or item.findtext(DC_DATE) or "")
        if title and at and url.startswith(("https://", "http://")):
            out.append({"title": title, "url": url, "press": press, "lang": "ko",
                        "at": at.astimezone(timezone.utc).isoformat(timespec="seconds")})
    return out


def articles(feeds: list[dict], get=fetch) -> tuple[list[dict], list[str]]:
    """모든 피드의 기사와, 받지 못한 언론사 이름."""
    jobs = [(feed["press"], url) for feed in feeds for url in feed["urls"]]

    def load(job):
        press, url = job
        try:
            return parse(get(url, tries=2, timeout=15).content, press)
        except (SourceError, ET.ParseError):
            return None

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(load, jobs))
    failed = sorted({press for (press, _), rows in zip(jobs, results) if rows is None})
    return [row for rows in results if rows for row in rows], failed
