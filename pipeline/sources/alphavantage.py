"""Alpha Vantage: 애널리스트 평균 목표주가와 투자의견 수. 무료 키는 하루 25회까지다."""
from __future__ import annotations

import time

from ..http import SourceError, get_json

URL = "https://www.alphavantage.co/query"
RATINGS = {"strong_buy": "AnalystRatingStrongBuy", "buy": "AnalystRatingBuy", "hold": "AnalystRatingHold",
           "sell": "AnalystRatingSell", "strong_sell": "AnalystRatingStrongSell"}


class RateLimited(SourceError):
    def __init__(self):
        super().__init__("www.alphavantage.co", "하루 한도 도달")


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def analyst(symbol: str, key: str, get=get_json, sleep=time.sleep) -> dict | None:
    """목표주가와 의견. 이 종목의 자료가 없으면 None."""
    params = {"function": "OVERVIEW", "symbol": symbol.replace(".", "-"), "apikey": key}
    for _ in range(3):
        sleep(1.3)  # 무료 키는 초당 1회 제한
        row = get(URL, params=params)
        # 안내문에는 키가 그대로 적혀 오기도 하므로 내용을 남기지 않는다
        notice = row.get("Information") or row.get("Note") or ""
        if "per second" not in notice:
            break
    if notice:
        raise RateLimited()
    if "Error Message" in row:
        raise SourceError("www.alphavantage.co", "키나 요청이 잘못됨")
    ratings = {k: int(_number(row.get(f)) or 0) for k, f in RATINGS.items()}
    target = _number(row.get("AnalystTargetPrice"))
    if target is None and not any(ratings.values()):
        return None
    return {"target": target, **ratings}
