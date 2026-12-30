"""Alpaca 무료 플랜: 미국 거래일, 주가 봉, 영어 뉴스.

무료 플랜은 전체 시장(SIP) 데이터를 주지만 최근 15분은 막혀 있어서 16분 전까지만 요청한다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ..http import get_json

DATA = "https://data.alpaca.markets"
TRADING = "https://paper-api.alpaca.markets"
ET = ZoneInfo("America/New_York")
DELAY = timedelta(minutes=16)
BAR = timedelta(minutes=15)
CHUNK = 200


@dataclass(frozen=True)
class Session:
    """거래일 하루. 조기 폐장과 서머타임은 거래소 달력과 시간대가 처리한다."""
    day: date
    open: datetime
    close: datetime

    def as_of(self, now: datetime) -> datetime:
        """완성된 15분봉이 어디까지 있는지."""
        done = min(now - DELAY, self.close)
        return self.open + max(0, (done - self.open) // BAR) * BAR


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Alpaca:
    def __init__(self, key_id: str, secret: str, get=get_json):
        self._headers = {"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret}
        self._get = get

    def last_sessions(self, now: datetime) -> tuple[Session, date]:
        """보여줄 거래일과 그 직전 거래일. 첫 15분봉이 나오기 전이면 전날을 보여준다."""
        today = now.astimezone(ET).date()
        rows = self._get(f"{TRADING}/v2/calendar", headers=self._headers,
                         params={"start": str(today - timedelta(days=14)), "end": str(today)})
        days = []
        for row in rows:
            day = date.fromisoformat(row["date"])
            hours = [datetime.combine(day, datetime.strptime(row[k], "%H:%M").time(), ET)
                     for k in ("open", "close")]
            days.append(Session(day, *hours))
        ready = [s for s in sorted(days, key=lambda s: s.day) if s.as_of(now) > s.open]
        return ready[-1], ready[-2].day

    def bars(self, symbols: list[str], timeframe: str, start: datetime, end: datetime) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for i in range(0, len(symbols), CHUNK):
            params = {"symbols": ",".join(symbols[i:i + CHUNK]), "timeframe": timeframe, "feed": "sip",
                      "start": _utc(start), "end": _utc(end), "adjustment": "split", "limit": 10000}
            while True:
                page = self._get(f"{DATA}/v2/stocks/bars", headers=self._headers, params=params)
                for symbol, rows in (page.get("bars") or {}).items():
                    out.setdefault(symbol, []).extend(rows)
                if not page.get("next_page_token"):
                    break
                params = {**params, "page_token": page["next_page_token"]}
        return out

    def news(self, symbol: str, since: datetime, limit: int = 10) -> list[dict]:
        """그 종목이 주인공인 영어 기사만. 종목이 여럿 묶인 모음 기사는 뺀다."""
        page = self._get(f"{DATA}/v1beta1/news", headers=self._headers,
                         params={"symbols": symbol, "start": _utc(since), "limit": limit, "sort": "desc"})
        return [
            {"title": n["headline"].strip(), "url": n["url"], "press": (n.get("source") or "Alpaca").title(),
             "lang": "en", "at": parse_time(n["created_at"]).isoformat(timespec="seconds")}
            for n in page.get("news") or []
            if n.get("headline") and (n.get("url") or "").startswith("https://") and len(n.get("symbols") or []) <= 3
        ]
