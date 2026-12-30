"""키 없이 화면을 확인하기 위한 샘플 데이터. 숫자와 기사는 모두 지어낸 것이고 화면에도 그렇게 표시된다."""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from .sources.alpaca import BAR, ET
from .update import frame, iso

STORIES = [
    ("good", "분기 실적이 시장 예상을 웃돌았다", 2), ("good", "대형 공급 계약을 따냈다…사상 최대 규모", 9),
    ("bad", "규제 당국 조사 소식에 주가 하락", 5), ("neutral", "내년 사업 계획을 공개했다", 14),
    ("good", "목표주가 상향…수요 회복 기대", 21), ("bad", "주력 제품 결함으로 리콜 검토", 30),
    ("neutral", "신임 임원을 선임했다", 41), ("bad", "비용 증가로 이익 전망을 낮췄다", 55),
]
PRESS = ["샘플일보", "샘플경제", "샘플뉴스"]


def build(cfg: dict, now: datetime) -> dict:
    rnd = random.Random(7)
    data = frame(cfg, None)
    day = now.astimezone(ET) - timedelta(days=1)
    while day.weekday() > 4:
        day -= timedelta(days=1)
    start = day.replace(hour=9, minute=30, second=0, microsecond=0)
    end = start.replace(hour=16, minute=0)
    count = (end - start) // BAR
    total = [0] * count
    for i, sec in enumerate(data["sectors"]):
        size = [150, 60, 70, 30, 55, 45, 40, 22, 12, 9, 10][i] * 1e9
        lean = [0.05, 0.03, -0.02, 0.012, 0.03, -0.035, 0.015, -0.05, 0.004, -0.006, 0.02][i]
        run, series = 0.0, []
        for k in range(count):
            run += size / count * (lean + rnd.gauss(0, 0.09))
            series.append(round(run))
            total[k] += round(run)
        sec.update(net=series[-1], turnover=round(size), ratio=series[-1] / size, count=20, series=series,
                   change=lean / 4 + rnd.gauss(0, 0.004))
    data["market"] = {"net": total[-1], "turnover": 503_000_000_000, "ratio": total[-1] / 503e9, "count": 503,
                      "total": 503, "series": total, "change": 0.0042}
    data["session"] = {"day": str(day.date()), "open": iso(start), "close": iso(end), "as_of": iso(end), "closed": True}

    for n, (symbol, d) in enumerate(data["stocks"].items()):
        price = round(rnd.uniform(40, 900), 2)
        target = round(price * rnd.uniform(0.92, 1.45), 2)
        d.update(price=price, change=rnd.gauss(0.002, 0.015), net=round(rnd.gauss(0, 4e8)),
                 turnover=round(rnd.uniform(1e9, 2e10)))
        if n % 11 != 10:
            votes = [rnd.randint(2, 14), rnd.randint(8, 34), rnd.randint(2, 16), rnd.randint(0, 3), rnd.randint(0, 2)]
            d["analyst"] = {"target": target, "at": iso(now),
                            **dict(zip(("strong_buy", "buy", "hold", "sell", "strong_sell"), votes))}
        d["range"] = {"at": iso(now), **({} if n % 3 == 2 else {
            "low": round(target * rnd.uniform(0.6, 0.8), 2), "median": target, "high": round(target * rnd.uniform(1.2, 1.5), 2)})}
        for i, (mood, text, hours) in enumerate(STORIES[:3 + (n * 5) % 6]):
            english = n % 4 == 3 and i % 2 == 1
            title = f"[샘플] {d['name']}, {text}"
            d["news"].append({"title": f"[Sample] {d['name_en']} headline {i + 1}" if english else title,
                              **({"ko": title} if english else {}), "url": f"https://example.com/{symbol}/{i}",
                              "press": "Sample Wire" if english else PRESS[(n + i) % 3], "mood": mood,
                              "lang": "en" if english else "ko",
                              "at": iso(now - timedelta(hours=hours, minutes=rnd.randint(0, 59)))})
        d["news"].sort(key=lambda item: item["at"], reverse=True)
    data["demo"] = True
    return data
