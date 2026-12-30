import json
from datetime import date, datetime, timedelta, timezone

import pytest

from pipeline import crypto, judge, run, update
from pipeline.http import SourceError
from pipeline.sources.alpaca import ET, Session

NOW = datetime(2026, 12, 29, 21, 37, tzinfo=timezone.utc)
PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def quick_keys(monkeypatch):
    monkeypatch.setattr(crypto, "ITERATIONS", 1000)


def test_lock_and_unlock():
    box = crypto.lock({"뉴스": "호재"}, PASSWORD)
    assert "호재" not in json.dumps(box, ensure_ascii=False)
    assert crypto.unlock(box, f" {PASSWORD} ") == {"뉴스": "호재"}
    with pytest.raises(crypto.WrongPassword):
        crypto.unlock(box, "wrong")
    again = crypto.lock({"뉴스": "호재"}, PASSWORD, crypto.b64decode(box["salt"]))
    assert again["salt"] == box["salt"] and again["iv"] != box["iv"]


def test_refuses_to_publish_without_a_long_password(tmp_path):
    with pytest.raises(SystemExit):
        run.main(["--out", str(tmp_path / "out")], {"SITE_PASSWORD": "short"}, NOW)
    assert not (tmp_path / "out").exists()


def test_previous_result(monkeypatch):
    box = crypto.lock({"v": 1}, PASSWORD)

    def answer(value):
        def get(url, params):
            if isinstance(value, Exception):
                raise value
            return value
        monkeypatch.setattr(run, "get_json", get)

    answer(box)
    assert run.previous("https://site/", PASSWORD)[0] == {"v": 1}
    assert run.previous("https://site/", "new password")[0] is None  # 비밀번호를 바꾼 경우
    answer(SourceError("site", 404))
    assert run.previous("https://site/", PASSWORD) == (None, None)  # 첫 실행
    answer(SourceError("site", 503))
    with pytest.raises(SystemExit):  # 잠깐 끊긴 것이면 지난 기록을 지우지 않고 멈춘다
        run.previous("https://site/", PASSWORD)


def test_two_runs_send_one_alert_and_keep_going_when_sources_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "MODEL", tmp_path / "none.gguf")
    article = {"title": "엔비디아 실적 발표", "url": "https://n.test/1", "press": "신문", "lang": "ko",
               "at": update.iso(NOW - timedelta(hours=1))}
    monkeypatch.setattr(update.rss, "articles", lambda feeds: ([article], []))
    published = {}

    def get(url, params):
        if not published:
            raise SourceError("site", 404)
        return published["box"]

    monkeypatch.setattr(run, "get_json", get)
    env = {"SITE_PASSWORD": PASSWORD, "SITE_URL": "https://site"}
    for hour, alert in ((0, True), (1, False), (24, True)):
        out = tmp_path / "out"
        run.main(["--out", str(out)], env, NOW + timedelta(hours=hour))
        published["box"] = json.loads((out / "site" / "data.json").read_text())
        data = crypto.unlock(published["box"], PASSWORD)
        assert (out / "alert.json").exists() == alert and bool(list(out.glob("daily/*.json"))) == alert
        assert len(data["stocks"]["NVDA"]["news"]) == 1 and data["stocks"]["NVDA"]["news"][0]["title"] == "엔비디아 실적 발표"
        assert data["sources"]["flow"]["error"] == "키 없음" and data["sources"]["judge"]["error"] == "판정 모델 없음"
        assert (out / "site" / "index.html").exists()


def test_unexpected_error_in_one_source_does_not_stop_the_run(capsys):
    data = {"sources": {"news": {"at": "어제", "note": "10건"}}}
    run.step(data, "news", "한국어 뉴스", NOW, lambda: 1 / 0)
    assert data["sources"]["news"] == {"at": "어제", "note": "10건", "error": "처리 중 오류"}
    run.step(data, "news", "한국어 뉴스", NOW, lambda: "12건")
    assert data["sources"]["news"] == {"at": update.iso(NOW), "note": "12건"}


class FakeModel:
    def __init__(self):
        self.asked = []

    def mood(self, stock, title):
        self.asked.append((stock, title))
        return "good"

    def translate(self, stock, title):
        self.asked.append(("번역", title))
        return f"{title} 번역"


def two_stocks():
    def n(title, lang="ko", **extra):
        return {"title": title, "lang": lang, **extra}

    return {"stocks": {"A": {"name": "가", "news": [n("가1"), n("가2"), n("Shared", "en")]},
                       "B": {"name": "나", "news": [n("나1", mood="bad"), n("Shared", "en")]}}}


def test_judge_takes_turns_and_reuses_translations():
    data, model = two_stocks(), FakeModel()
    assert judge.fill(data, model, 60, clock=lambda: 0) == "판정 4건, 번역 2건"
    assert model.asked == [("가", "가1"), ("가", "가2"), ("나", "Shared"), ("가", "Shared"), ("번역", "Shared")]
    assert data["stocks"]["B"]["news"][0]["mood"] == "bad" and data["stocks"]["A"]["news"][2]["ko"] == "Shared 번역"
    assert judge.fill(data, model, 60, clock=lambda: 0) == "판정 0건, 번역 0건" and len(model.asked) == 5


def test_judge_stops_when_time_is_up_and_continues_next_time():
    data, model, ticks = two_stocks(), FakeModel(), iter(range(100))
    note = judge.fill(data, model, 3, clock=lambda: next(ticks))
    assert note == "판정 2건, 번역 0건, 다음으로 미룬 기사 2건"
    assert judge.fill(data, model, 60, clock=lambda: 0) == "판정 2건, 번역 2건"


def test_snapshot_keeps_only_the_last_day():
    data = {"stocks": {"A": {"news": [{"at": update.iso(NOW - timedelta(hours=h))} for h in (1, 30)]}}}
    assert len(run.snapshot(data, NOW)["stocks"]["A"]["news"]) == 1 and len(data["stocks"]["A"]["news"]) == 2


class SummerDay:
    """2026-07-01 하루. 기술 섹터와 지수만 고가로 끝나고 나머지는 저가로 끝난다."""
    up = {*run.load("sp500")["sectors"]["Information Technology"], "SPY"}
    session = Session(date(2026, 7, 1), datetime(2026, 7, 1, 9, 30, tzinfo=ET), datetime(2026, 7, 1, 16, tzinfo=ET))

    def __init__(self, *keys):
        assert keys == ("id", "secret")

    def last_sessions(self, now):
        return self.session, date(2026, 6, 30)

    def bars(self, symbols, timeframe, start, end):
        if timeframe == "1Day":
            return {s: [{"t": "2026-06-30T04:00:00Z", "c": 10}, {"t": "2026-07-01T04:00:00Z", "c": 12}] for s in symbols}
        bar = {"t": "2026-07-01T13:30:00Z", "h": 12, "l": 10, "v": 1e8, "vw": 11}
        return {s: [{**bar, "c": 12 if s in self.up else 10}] for s in symbols}

    def news(self, symbol, since):
        return []


def test_whole_day_alert_in_the_evening_then_again_next_morning(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "MODEL", tmp_path / "none.gguf")
    monkeypatch.setattr(run, "Alpaca", SummerDay)
    monkeypatch.setattr(run.update.rss, "articles", lambda feeds: ([], ["모든 언론사"]))
    monkeypatch.setattr(update.analysts, "__defaults__", (lambda symbol, key: {"target": 15.0, "buy": 1},))
    published = {}

    def get(url, params):
        if not published:
            raise SourceError("site", 404)
        return published["box"]

    monkeypatch.setattr(run, "get_json", get)
    env = {"SITE_PASSWORD": PASSWORD, "SITE_URL": "https://site",
           "ALPACA_KEY_ID": "id", "ALPACA_SECRET_KEY": "secret", "ALPHAVANTAGE_KEY": "av"}
    # 한국 시간 7월 1일 23:37(장중)에 처음 켜고, 다음 날 06:37(장 마감 뒤)에 다시 실행된다
    for now, closed in (("2026-07-01T14:37:00+00:00", False), ("2026-07-01T21:37:00+00:00", True)):
        run.main(["--out", str(tmp_path / "out")], env, datetime.fromisoformat(now))
        published["box"] = json.loads((tmp_path / "out" / "site" / "data.json").read_text())
        data = crypto.unlock(published["box"], PASSWORD)
        alert = json.loads((tmp_path / "out" / "alert.json").read_text())
        assert alert["title"].startswith("돈이 기술로 들어오고")
        assert "S&P 500 +20.00%" in alert["message"] and data["session"]["closed"] == closed
        assert data["market"]["count"] == data["market"]["total"] == 503
        assert data["stocks"]["NVDA"]["price"] == 12 and data["stocks"]["NVDA"]["analyst"]["target"] == 15.0
        assert data["stocks"]["NVDA"]["net"] == 1_100_000_000 and data["sources"]["news"]["error"]
    assert data["alert"] == {"date": "2026-07-02", "session": "2026-07-01"}
