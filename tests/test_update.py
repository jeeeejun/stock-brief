from datetime import date, datetime, timedelta, timezone

import pytest

from pipeline import news, notify, update
from pipeline.http import SourceError
from pipeline.run import load
from pipeline.sources import alphavantage
from pipeline.sources.alpaca import ET, Session

NOW = datetime(2026, 12, 29, 21, 37, tzinfo=timezone.utc)
CFG = {"index": "SPY", "sectors": [
    {"id": "tech", "name": "기술", "hint": "", "gics": "IT", "etf": "XLK", "stocks": [
        {"symbol": "NVDA", "name": "엔비디아", "name_en": "NVIDIA", "include": ["엔비디아"], "include_en": ["Nvidia"]},
        {"symbol": "AAPL", "name": "애플", "name_en": "Apple", "include": ["애플"], "include_en": ["Apple"]}]},
    {"id": "energy", "name": "에너지", "hint": "", "gics": "Energy", "etf": "XLE", "stocks": [
        {"symbol": "XOM", "name": "엑손모빌", "name_en": "Exxon", "include": ["엑손"], "include_en": ["Exxon"]}]}]}
SP500 = {"IT": ["AAPL", "MSFT"], "Energy": ["XOM"]}


def item(title, hours=1, **extra):
    at = (NOW - timedelta(hours=hours)).isoformat(timespec="seconds")
    return {"title": title, "url": f"https://n.test/{title}", "press": "신문", "lang": "ko", "at": at, **extra}


class FakeAlpaca:
    session = Session(date(2026, 12, 29), datetime(2026, 12, 29, 9, 30, tzinfo=ET), datetime(2026, 12, 29, 16, tzinfo=ET))

    def last_sessions(self, now):
        return self.session, date(2026, 12, 28)

    def bars(self, symbols, timeframe, start, end):
        if timeframe == "1Day":
            return {s: [{"t": "2026-12-28T05:00:00Z", "c": 100}, {"t": "2026-12-29T05:00:00Z", "c": 110}] for s in symbols}
        up = {"t": "2026-12-29T14:30:00Z", "h": 12, "l": 10, "c": 12, "v": 100, "vw": 11}
        return {s: [{**up, "c": 10} if s == "XOM" else up] for s in symbols if s != "MSFT"}

    def news(self, symbol, since):
        return [item(t, lang="en") for t in ("Citi Maintains Buy on Exxon, Raises Price Target to $140",
                                             "UBS Maintains Buy on Exxon, Raises Price Target to $145", "Oil stocks today")]


def test_flows_fill_sectors_market_and_prices():
    data = update.frame(CFG, None)
    note = update.flows(data, CFG, SP500, FakeAlpaca(), NOW)
    tech, energy = data["sectors"]
    assert (tech["net"], energy["net"]) == (2200, -1100)  # NVDA·AAPL 유입, MSFT는 거래 없음
    assert (tech["count"], data["market"]["total"], data["market"]["count"]) == (2, 4, 3)
    assert data["market"]["net"] == 1100 and len(tech["series"]) == 26
    assert data["stocks"]["NVDA"]["price"] == 110  # 장이 끝나면 15분봉이 아니라 공식 종가
    assert data["stocks"]["NVDA"]["change"] == pytest.approx(0.1)
    assert data["session"]["closed"] and "4종목 중 3종목" in note


def test_flows_during_the_day_use_the_latest_bar():
    data = update.frame(CFG, None)
    update.flows(data, CFG, SP500, FakeAlpaca(), datetime(2026, 12, 29, 15, 1, tzinfo=timezone.utc))
    assert data["stocks"]["NVDA"]["price"] == 12 and not data["session"]["closed"]


def test_frame_keeps_history_and_drops_removed_stocks():
    prev = update.frame(CFG, None)
    prev["stocks"]["NVDA"]["news"] = [item("엔비디아 소식")]
    prev["stocks"]["OLD"] = {"news": []}
    prev["sectors"][0]["net"] = 5
    data = update.frame(CFG, prev)
    assert data["stocks"]["NVDA"]["news"] and "OLD" not in data["stocks"] and data["sectors"][0]["net"] == 5


def test_korean_news_goes_to_every_stock_in_the_title(monkeypatch):
    rows = [item("엔비디아·애플 동반 상승"), item("관계없는 기사")]
    monkeypatch.setattr(update.rss, "articles", lambda feeds: (rows, ["고장난신문"]))
    data = update.frame(CFG, None)
    note = update.korean_news(data, CFG, [], NOW)
    assert [len(data["stocks"][s]["news"]) for s in ("NVDA", "AAPL", "XOM")] == [1, 1, 0]
    assert "고장난신문" in note
    monkeypatch.setattr(update.rss, "articles", lambda feeds: ([], ["전부"]))
    with pytest.raises(SourceError):
        update.korean_news(data, CFG, [], NOW)


def test_english_news_only_fills_thin_stocks():
    data = update.frame(CFG, None)
    data["stocks"]["NVDA"]["news"] = [item(f"엔비디아 {w}") for w in ("실적", "신제품 공개", "소송 합의", "공장 증설", "배당 확대")]
    update.english_news(data, CFG, FakeAlpaca(), NOW)
    assert all(n["lang"] == "ko" for n in data["stocks"]["NVDA"]["news"])
    assert [n["lang"] for n in data["stocks"]["XOM"]["news"]] == ["en", "en"]  # 이름이 없는 제목은 빠지고 비슷한 의견은 둘 다 남는다


def test_merge_skips_copies_and_old_items_and_future_dates():
    old = [item("엔비디아, 사상 최대 실적 발표", 3)]
    new = [item("[속보] 엔비디아, 사상 최대 실적 발표!", 2), item("엔비디아 신제품 공개", 1), item("엔비디아 옛 소식", 24 * 8),
           item("엔비디아 예약 기사", -5)]
    out = news.merge(old, new, NOW)
    assert [n["title"] for n in out] == ["엔비디아 예약 기사", "엔비디아 신제품 공개", "엔비디아, 사상 최대 실적 발표"]
    assert out[0]["at"] == NOW.isoformat(timespec="seconds")


@pytest.mark.parametrize("title, names", [
    ("메타가 AI로 광고 단가를 끌어올린 비법", ["메타"]), ("아마존·메타 최선호주", ["아마존", "메타"]), ("메타버스 열풍 끝났나", []),
    ("메타브랜딩 1기 선정", []), ("비자·마스터카드 동반 하락", ["비자", "마스터카드"]), ("美 비자 발급 중단", []), ("비자금 수사 확대", []),
    ("MS는 왜 떨어졌나", ["마이크로소프트"]), ("JP모건, 엔비디아 목표가 상향", ["엔비디아"]), ("아마존식 혁신", []),
    ("파인애플 값 급등", []), ("엑슨모빌에 15억달러", ["엑손모빌"]),
])
def test_stock_names_do_not_match_lookalikes(title, names):
    stocks = [s for sec in load("us")["sectors"] for s in sec["stocks"]]
    assert sorted(s["name"] for s in stocks if news.is_about(title, s)) == sorted(names)


def test_config_covers_the_index_once():
    us, sp = load("us"), load("sp500")["sectors"]
    everyone = [s for group in sp.values() for s in group]
    assert len(everyone) == len(set(everyone)) and [s["gics"] for s in us["sectors"]] == list(sp)
    assert all(s["symbol"] in sp[sec["gics"]] for sec in us["sectors"] for s in sec["stocks"])


def test_analysts_start_with_each_sectors_leader_and_stop_at_the_limit():
    data, asked = update.frame(CFG, None), []

    def fetch(symbol, key):
        if len(asked) == 2:
            raise alphavantage.RateLimited()
        asked.append(symbol)
        return {"target": 1.0} if symbol == "NVDA" else None

    update.analysts(data, "key", NOW, fetch)
    assert asked == ["NVDA", "XOM"]
    assert "target" not in data["stocks"]["XOM"]["analyst"]  # 자료가 없는 종목도 하루 동안 다시 묻지 않는다
    assert update._stale(data, "analyst", NOW + timedelta(hours=1)) == ["AAPL"]
    assert update._stale(data, "analyst", NOW + timedelta(hours=21)) == ["AAPL", "NVDA", "XOM"]


def ready():
    data = update.frame(CFG, None)
    update.flows(data, CFG, SP500, FakeAlpaca(), NOW)
    data["stocks"]["NVDA"]["news"] = [item("엔비디아 실적 호조에 급등", mood="good"), item("엔비디아 실적 호조로 상승", 2, mood="good"),
                                      item("엔비디아 신제품", 3, mood="good"), item("오래된 호재", 30, mood="good")]
    data["stocks"]["XOM"]["news"] = [item("Exxon cut", mood="bad", lang="en", ko="엑손모빌 목표가 하향")]
    return data


def test_alert_text_and_holiday_version():
    data = ready()
    out = notify.compose(data, NOW)
    assert out["title"] == "돈이 기술로 들어오고 에너지에서 빠졌어요"
    assert "호재 | 엔비디아: 엔비디아 실적 호조" in out["message"] and "악재 | 엑손모빌: 엑손모빌 목표가 하향" in out["message"]
    data["alert"] = {"date": "2026-12-30", "session": "2026-12-29"}
    out = notify.compose(data, NOW)
    assert "S&P" not in out["message"] and "호재" in out["message"]


def test_alert_says_so_when_prices_could_not_be_fetched():
    data = ready()
    data["alert"] = {"date": "2026-12-30", "session": "2026-12-29"}
    data["sources"]["flow"] = {"error": "data.alpaca.markets: 401"}
    assert notify.compose(data, NOW)["title"] == "자금 흐름을 받지 못했어요"


def test_alert_never_calls_an_inflow_the_top_outflow():
    data = ready()
    data["sectors"][1]["net"] = 500
    message = notify.compose(data, NOW)["message"]
    assert "유입 1위 기술" in message and "유출 1위" not in message


def test_alert_is_due_once_a_day_after_0630_kst():
    data = {"alert": None}
    assert not notify.due(data, datetime(2026, 12, 29, 21, 29, tzinfo=timezone.utc))
    assert notify.due(data, datetime(2026, 12, 29, 21, 30, tzinfo=timezone.utc))
    data["alert"] = {"date": "2026-12-30"}
    assert not notify.due(data, datetime(2026, 12, 30, 14, 0, tzinfo=timezone.utc))
    assert notify.due(data, datetime(2026, 12, 30, 22, 0, tzinfo=timezone.utc))


def test_summary_wording():
    def s(**nets):
        return notify.summary([{"name": n, "net": v} for n, v in nets.items()])

    assert s(금융=5, 헬스케어=-3) == "돈이 금융으로 들어오고 헬스케어에서 빠졌어요"
    assert s(금융=5, 소재=1).startswith("모든 섹터에 돈이 들어왔고, 금융")
    assert s(금융=-5, 소재=-1).startswith("모든 섹터에서 돈이 빠졌고, 금융")
    assert notify.summary([{"name": "금융"}]) == ""


def test_alert_send_retries_then_fails_loudly_without_the_topic():
    calls = []

    class Reply:
        def __init__(self, status):
            self.status_code = status

    def post(url, json, **kwargs):
        calls.append(json)
        return Reply(500 if len(calls) < 3 else 200)

    notify.send("secret-topic", {"title": "t", "message": "m"}, "https://site", post=post, sleep=lambda s: None)
    assert len(calls) == 3 and calls[0]["click"] == "https://site"
    with pytest.raises(SystemExit) as e:
        notify.send("secret-topic", {}, None, post=lambda *a, **k: Reply(500), sleep=lambda s: None)
    assert "secret-topic" not in str(e.value)
