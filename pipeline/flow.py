"""섹터별 자금 흐름 추정.

15분봉마다 `거래대금 × 봉 안에서 종가 위치(-1~+1)`를 구해 더한다(체이킨 머니플로우 방식).
종가가 고가에 가까우면 매수 우위, 저가에 가까우면 매도 우위로 본다. 실제 입출금이 아니라 추정치다.
"""
from __future__ import annotations

from datetime import datetime

from .sources.alpaca import BAR, ET, parse_time


def bar_flow(bar: dict) -> tuple[float, float]:
    """봉 하나의 (순유입 추정액, 거래대금)."""
    high, low, close = bar["h"], bar["l"], bar["c"]
    turnover = (bar.get("vw") or (high + low + close) / 3) * bar["v"]
    if high <= low:
        return 0.0, turnover
    return (2 * close - high - low) / (high - low) * turnover, turnover


def slots(start: datetime, end: datetime) -> list[datetime]:
    return [start + i * BAR for i in range((end - start) // BAR)]


def stock_flow(bars: list[dict], start: datetime, end: datetime) -> dict:
    """정규장 봉만 써서 한 종목의 흐름을 낸다. 거래가 없던 시간은 0이다."""
    times = slots(start, end)
    net = dict.fromkeys(times, 0.0)
    turnover = volume = 0.0
    last = None
    for bar in bars:
        at = parse_time(bar["t"]).astimezone(ET)
        if at not in net:
            continue
        flow, amount = bar_flow(bar)
        net[at] += flow
        turnover += amount
        volume += bar["v"]
        last = bar["c"]
    return {"by_slot": [net[t] for t in times], "net": sum(net.values()),
            "turnover": turnover, "volume": volume, "last": last}


def sector_flow(flows: list[dict], start: datetime, end: datetime) -> dict:
    """종목 흐름을 섹터로 합친다. series는 장 시작부터 15분마다 쌓인 순유입액이다."""
    total, series = 0.0, []
    for i in range(len(slots(start, end))):
        total += sum(f["by_slot"][i] for f in flows)
        series.append(round(total))
    turnover = sum(f["turnover"] for f in flows)
    return {"net": round(total), "turnover": round(turnover),
            "ratio": total / turnover if turnover else 0.0,
            "count": sum(f["last"] is not None for f in flows), "series": series}
