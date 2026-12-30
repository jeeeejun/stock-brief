"""종목별 뉴스 목록: 어느 종목 이야기인지 고르고, 같은 기사를 빼고, 오래된 것을 지운다."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

KEEP = timedelta(days=7)
MAX = 40
SAME = 0.6


def is_about(title: str, stock: dict, names: str = "include") -> bool:
    """제목에 종목 이름이 있어야 그 종목의 뉴스로 본다. 영어 제목은 names="include_en"으로 찾는다."""
    return (any(re.search(p, title, re.I) for p in stock[names])
            and not any(word in title for word in stock.get("exclude", [])))


def _pairs(title: str) -> set[str]:
    text = re.sub(r"\[[^\]]*\]|[^0-9A-Za-z가-힣]", "", title).lower()
    return {text[i:i + 2] for i in range(len(text) - 1)}


def similarity(a: str, b: str) -> float:
    """두 제목에서 겹치는 글자쌍의 비율(0~1)."""
    x, y = _pairs(a), _pairs(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def merge(old: list[dict], new: list[dict], now: datetime) -> list[dict]:
    """기존 목록에 새 기사를 더한다. 이미 있거나 여러 언론사가 거의 같은 제목으로 낸 기사는 넘긴다."""
    out = list(old)
    latest = now.isoformat(timespec="seconds")
    for item in sorted(new, key=lambda n: n["at"]):
        copies = out if item["lang"] == "ko" else []  # 영어는 한 곳에서만 받고, 증권사별 의견 제목이 서로 비슷하다
        if any(item["url"] == o["url"] for o in out) or any(similarity(item["title"], o["title"]) >= SAME for o in copies):
            continue
        out.append({**item, "at": min(item["at"], latest)})
    oldest = (now - KEEP).isoformat(timespec="seconds")
    return sorted((n for n in out if n["at"] >= oldest), key=lambda n: n["at"], reverse=True)[:MAX]


def headline(items: list[dict], mood: str) -> dict | None:
    """같은 판정의 기사 가운데 여러 곳에서 가장 많이 다룬 것."""
    group = [n for n in items if n.get("mood") == mood]
    return max(group, key=lambda n: sum(similarity(n["title"], o["title"]) for o in group), default=None)
