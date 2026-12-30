"""아침 요약 알림. 무료 앱 ntfy로 하루 한 번 보낸다."""
from __future__ import annotations

import json
import os
import sys
import time as clock
from datetime import datetime, time, timedelta

import requests

from . import news
from .http import USER_AGENT
from .sources.rss import KST

SERVER = "https://ntfy.sh"
FROM = time(6, 30)


def due(data: dict, now: datetime) -> bool:
    """한국 시간 06:30이 지났고 오늘 아직 보내지 않았으면."""
    local = now.astimezone(KST)
    return local.time() >= FROM and (data.get("alert") or {}).get("date") != str(local.date())


def money(value: float) -> str:
    amount = abs(value) / 1e8
    return f"{'+' if value >= 0 else '-'}{amount:,.{0 if amount >= 10 else 1}f}억 달러"


def _toward(name: str) -> str:
    """받침에 맞춰 '로/으로'를 붙인다."""
    last = (ord(name[-1]) - 0xAC00) % 28
    return name + ("로" if last in (0, 8) else "으로")


def summary(sectors: list[dict]) -> str:
    """돈이 가장 많이 들어온 곳과 빠진 곳을 한 줄로."""
    ranked = sorted((s for s in sectors if "net" in s), key=lambda s: s["net"])
    if not ranked:
        return ""
    low, high = ranked[0], ranked[-1]
    if low["net"] >= 0:
        return f"모든 섹터에 돈이 들어왔고, {high['name']} 쪽이 가장 많아요"
    if high["net"] <= 0:
        return f"모든 섹터에서 돈이 빠졌고, {low['name']} 쪽이 가장 많아요"
    return f"돈이 {_toward(high['name'])} 들어오고 {low['name']}에서 빠졌어요"


def compose(data: dict, now: datetime) -> dict:
    lines = []
    session = data.get("session")
    fresh = session and session["day"] != (data.get("alert") or {}).get("session")
    if fresh:
        title = summary(data["sectors"])
        ranked = sorted(data["sectors"], key=lambda s: s["net"])
        change = data["market"]["change"]
        lines.append((f"S&P 500 {change:+.2%} · " if change is not None else "") + f"시장 전체 {money(data['market']['net'])}")
        if ranked[-1]["net"] > 0:
            lines.append(f"유입 1위 {ranked[-1]['name']} {money(ranked[-1]['net'])}")
        if ranked[0]["net"] < 0:
            lines.append(f"유출 1위 {ranked[0]['name']} {money(ranked[0]['net'])}")
    elif data["sources"].get("flow", {}).get("error"):
        title = "자금 흐름을 받지 못했어요"
    else:
        title = "밤사이 새로 끝난 미국 장이 없어요"
    since = (now - timedelta(hours=24)).isoformat(timespec="seconds")
    recent = {s: [n for n in d["news"] if n["at"] >= since] for s, d in data["stocks"].items()}
    for mood, label in (("good", "호재"), ("bad", "악재")):
        busiest = max(recent, key=lambda s: sum(n.get("mood") == mood for n in recent[s]))
        top = news.headline(recent[busiest], mood)
        if top:
            lines.append(f"{label} | {data['stocks'][busiest]['name']}: {top.get('ko') or top['title']}")
    return {"title": title, "message": "\n".join(lines) or "새 소식이 없어요"}


def send(topic: str, alert: dict, click: str | None, post=requests.post, sleep=clock.sleep) -> None:
    body = {"topic": topic, "tags": ["chart_with_upwards_trend"], **alert, **({"click": click} if click else {})}
    status: int | str = "연결 실패"
    for attempt in range(4):
        if attempt:
            sleep(5 * attempt)
        try:
            res = post(SERVER, json=body, headers={"User-Agent": USER_AGENT}, timeout=20)
        except requests.RequestException as e:
            status = type(e).__name__
            continue
        if res.status_code == 200:
            return
        status = res.status_code
    raise SystemExit(f"::error title=아침 알림::보내지 못했어요 ({status})")


if __name__ == "__main__":
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if topic:
        with open(sys.argv[1], encoding="utf-8") as f:
            send(topic, json.load(f), os.environ.get("SITE_URL"))
    print("::notice title=아침 알림::" + ("보냈어요" if topic else "NTFY_TOPIC이 없어 보내지 않았어요"))
