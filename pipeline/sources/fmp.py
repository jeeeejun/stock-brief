"""Financial Modeling Prep(선택): 목표주가 최저·중간·최고. 무료 키는 정해진 종목만 준다."""
from __future__ import annotations

from ..http import SourceError, get_json

URL = "https://financialmodelingprep.com/stable/price-target-consensus"


def price_range(symbol: str, key: str, get=get_json) -> dict | None:
    """무료 지원 밖의 종목이면 None."""
    try:
        rows = get(URL, params={"symbol": symbol.replace(".", "-")}, headers={"apikey": key})
    except SourceError as e:
        if e.status in (402, 403):
            return None
        raise
    if not isinstance(rows, list) or not rows or not rows[0].get("targetHigh"):
        return None
    row = rows[0]
    return {"low": row["targetLow"], "median": row.get("targetMedian"), "high": row["targetHigh"]}
