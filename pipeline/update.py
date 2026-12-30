"""이전 결과에 새 데이터를 더한다. 출처마다 함수가 하나씩이고, 끝나면 무엇을 했는지 한 줄로 돌려준다."""
from __future__ import annotations

from datetime import datetime, timedelta

from . import news
from .flow import sector_flow, stock_flow
from .http import SourceError
from .sources import alphavantage, fmp, rss
from .sources.alpaca import ET, Alpaca, parse_time

ENOUGH_KOREAN = 5
STALE = timedelta(hours=20)


def iso(at: datetime) -> str:
    return at.isoformat(timespec="seconds")


def frame(cfg: dict, prev: dict | None) -> dict:
    """설정 파일대로 빈 틀을 만들고 이전 결과를 옮겨 담는다. 설정에서 빠진 종목은 사라진다."""
    prev = prev or {}
    old_sectors = {s["id"]: s for s in prev.get("sectors", [])}
    old_stocks = prev.get("stocks", {})
    sectors, stocks = [], {}
    for sec in cfg["sectors"]:
        symbols = [s["symbol"] for s in sec["stocks"]]
        flow = {k: v for k, v in old_sectors.get(sec["id"], {}).items()
                if k in ("net", "turnover", "ratio", "count", "series", "change")}
        sectors.append({"id": sec["id"], "name": sec["name"], "hint": sec["hint"], "stocks": symbols, **flow})
        for s in sec["stocks"]:
            stocks[s["symbol"]] = {"news": [], **old_stocks.get(s["symbol"], {}),
                                   "name": s["name"], "name_en": s["name_en"], "sector": sec["id"]}
    return {"v": 1, "updated": prev.get("updated"), "session": prev.get("session"), "market": prev.get("market"),
            "alert": prev.get("alert"), "sources": dict(prev.get("sources", {})),
            "sectors": sectors, "stocks": stocks}


def flows(data: dict, cfg: dict, sp500: dict, alpaca: Alpaca, now: datetime) -> str:
    session, prev_day = alpaca.last_sessions(now)
    as_of = session.as_of(now)
    closed = as_of >= session.close
    priced = [cfg["index"], *(s["etf"] for s in cfg["sectors"]), *data["stocks"]]
    members = {s["id"]: sorted({*sp500[s["gics"]], *(x["symbol"] for x in s["stocks"])}) for s in cfg["sectors"]}
    symbols = sorted({*priced, *(m for group in members.values() for m in group)})

    bars = alpaca.bars(symbols, "15Min", session.open, as_of)
    flow = {s: stock_flow(bars.get(s, []), session.open, as_of) for s in symbols}
    midnight = datetime.combine(prev_day, datetime.min.time(), ET)
    closes = {s: {parse_time(b["t"]).astimezone(ET).date(): b["c"] for b in rows}
              for s, rows in alpaca.bars(priced, "1Day", midnight, as_of).items()}

    def price(symbol: str) -> tuple[float | None, float | None]:
        """현재가와 전날 종가 대비 등락률. 장이 끝나면 공식 종가를 쓴다."""
        days = closes.get(symbol, {})
        now_price = (days.get(session.day) if closed else None) or flow[symbol]["last"]
        before = days.get(prev_day)
        return now_price, now_price / before - 1 if now_price and before else None

    by_id = {s["id"]: s for s in data["sectors"]}
    for sec in cfg["sectors"]:
        by_id[sec["id"]].update(sector_flow([flow[m] for m in members[sec["id"]]], session.open, as_of),
                                change=price(sec["etf"])[1])
    everyone = [flow[m] for group in members.values() for m in group]
    data["market"] = {**sector_flow(everyone, session.open, as_of), "total": len(everyone),
                      "change": price(cfg["index"])[1]}
    for symbol, stock in data["stocks"].items():
        value, change = price(symbol)
        stock.update(price=value, change=change, net=round(flow[symbol]["net"]),
                     turnover=round(flow[symbol]["turnover"]))
    data["session"] = {"day": str(session.day), "open": iso(session.open), "close": iso(session.close),
                       "as_of": iso(as_of), "closed": closed}
    return f"{data['market']['total']}종목 중 {data['market']['count']}종목, {session.day} {as_of:%H:%M} 뉴욕 시간까지"


def korean_news(data: dict, cfg: dict, feeds: list[dict], now: datetime) -> str:
    items, failed = rss.articles(feeds)
    if not items:
        raise SourceError("언론사 RSS", "모두 실패")
    found = 0
    for sec in cfg["sectors"]:
        for stock in sec["stocks"]:
            mine = [n for n in items if news.is_about(n["title"], stock)]
            target = data["stocks"][stock["symbol"]]
            target["news"] = news.merge(target["news"], mine, now)
            found += len(mine)
    note = f"기사 {len(items)}건에서 종목 기사 {found}건"
    return note + (f", 실패: {', '.join(failed)}" if failed else "")


def english_news(data: dict, cfg: dict, alpaca: Alpaca, now: datetime) -> str:
    """한국어 기사가 적은 종목만 영어 기사로 채운다."""
    thin = found = 0
    for stock in (s for sec in cfg["sectors"] for s in sec["stocks"]):
        target = data["stocks"][stock["symbol"]]
        if sum(n["lang"] == "ko" for n in target["news"]) >= ENOUGH_KOREAN:
            continue
        mine = [n for n in alpaca.news(stock["symbol"], now - news.KEEP) if news.is_about(n["title"], stock, "include_en")]
        target["news"] = news.merge(target["news"], mine, now)
        thin += 1
        found += len(mine)
    return f"한국어 기사가 적은 {thin}종목에 영어 기사 {found}건"


def _stale(data: dict, field: str, now: datetime) -> list[str]:
    """오래된 종목부터. 처음에는 섹터마다 첫 번째 종목부터 채운다."""
    rank = {s: i for sec in data["sectors"] for i, s in enumerate(sec["stocks"])}
    limit = iso(now - STALE)
    at = {s: d.get(field, {}).get("at", "") for s, d in data["stocks"].items()}
    return sorted((s for s in at if at[s] < limit), key=lambda s: (at[s], rank[s]))


def analysts(data: dict, key: str, now: datetime, fetch=alphavantage.analyst) -> str:
    done = 0
    for symbol in _stale(data, "analyst", now):
        try:
            row = fetch(symbol, key)
        except alphavantage.RateLimited:
            break
        data["stocks"][symbol]["analyst"] = {**(row or {}), "at": iso(now)}
        done += 1
    filled = sum("target" in d.get("analyst", {}) for d in data["stocks"].values())
    return f"이번에 {done}종목, 전체 {len(data['stocks'])}종목 중 {filled}종목"


def ranges(data: dict, key: str, now: datetime, fetch=fmp.price_range) -> str:
    for symbol in _stale(data, "range", now):
        data["stocks"][symbol]["range"] = {**(fetch(symbol, key) or {}), "at": iso(now)}
    filled = sum("low" in d.get("range", {}) for d in data["stocks"].values())
    return f"전체 {len(data['stocks'])}종목 중 {filled}종목"
