from datetime import date, datetime, timedelta, timezone

import pytest

from pipeline.flow import bar_flow, sector_flow, stock_flow
from pipeline.sources.alpaca import ET, Alpaca, Session


def bar(at, h, l, c, v, vw=None):
    return {"t": at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "h": h, "l": l, "c": c, "v": v, "vw": vw}


def test_bar_flow_by_hand():
    # 고가 12, 저가 10, 종가 11.5 → 위치 (1.5-0.5)/2 = +0.5, 거래대금 11 × 100 = 1100
    assert bar_flow({"h": 12, "l": 10, "c": 11.5, "v": 100, "vw": 11}) == (550, 1100)
    assert bar_flow({"h": 12, "l": 10, "c": 10, "v": 100, "vw": 11})[0] == -1100  # 저가 마감 = 전부 유출
    assert bar_flow({"h": 10, "l": 10, "c": 10, "v": 100, "vw": 10}) == (0, 1000)  # 움직임이 없으면 0


def test_stock_and_sector_flow_accumulate_and_ignore_after_hours():
    start = datetime(2026, 12, 29, 9, 30, tzinfo=ET)
    end = start + timedelta(minutes=45)
    a = stock_flow([bar(start, 12, 10, 12, 10, 11), bar(start + timedelta(minutes=30), 12, 10, 10, 10, 11),
                    bar(end, 99, 1, 99, 999, 50)], start, end)  # 두 번째 봉은 거래 없음, 마지막은 범위 밖
    assert a["by_slot"] == [110, 0, -110]
    assert (a["net"], a["turnover"], a["last"]) == (0, 220, 10)
    b = stock_flow([bar(start, 12, 10, 12, 20, 11)], start, end)
    empty = stock_flow([], start, end)
    sec = sector_flow([a, b, empty], start, end)
    assert sec["series"] == [330, 330, 220]
    assert (sec["net"], sec["turnover"], sec["count"]) == (220, 440, 2)
    assert sec["ratio"] == pytest.approx(0.5)


def test_sector_flow_without_data_is_zero_not_error():
    start = datetime(2026, 12, 29, 9, 30, tzinfo=ET)
    assert sector_flow([], start, start)["ratio"] == 0


@pytest.mark.parametrize("now, as_of", [
    ("2026-12-29T14:50:00", "09:30"),  # 09:50, 첫 봉은 16분이 지나야 쓸 수 있다
    ("2026-12-29T15:01:00", "09:45"),
    ("2026-12-29T20:37:00", "15:15"),
    ("2026-12-29T21:16:00", "16:00"),
    ("2026-12-30T03:00:00", "16:00"),
])
def test_as_of_only_counts_finished_bars(now, as_of):
    s = Session(date(2026, 12, 29), datetime(2026, 12, 29, 9, 30, tzinfo=ET), datetime(2026, 12, 29, 16, tzinfo=ET))
    assert s.as_of(datetime.fromisoformat(now + "+00:00")).strftime("%H:%M") == as_of


def sessions(rows, now):
    client = Alpaca("k", "s", get=lambda *a, **k: rows)
    return client.last_sessions(datetime.fromisoformat(now + "+00:00"))


def test_last_sessions_holiday_weekend_and_early_close():
    rows = [{"date": "2026-12-23", "open": "09:30", "close": "16:00"},
            {"date": "2026-12-24", "open": "09:30", "close": "13:00"},
            {"date": "2026-12-28", "open": "09:30", "close": "16:00"}]
    # 월요일 개장 직후에는 아직 볼 봉이 없어 조기 폐장한 24일을 보여준다
    s, prev = sessions(rows, "2026-12-28T14:40:00")
    assert (s.day, prev) == (date(2026, 12, 24), date(2026, 12, 23))
    assert s.as_of(datetime.fromisoformat("2026-12-28T14:40:00+00:00")).strftime("%H:%M") == "13:00"
    s, prev = sessions(rows, "2026-12-28T15:01:00")
    assert (s.day, prev) == (date(2026, 12, 28), date(2026, 12, 24))


def test_summer_time_shifts_utc_open():
    rows = [{"date": "2026-07-01", "open": "09:30", "close": "16:00"},
            {"date": "2026-07-02", "open": "09:30", "close": "16:00"}]
    s, _ = sessions(rows, "2026-07-02T14:01:00")
    assert s.open.astimezone(timezone.utc).hour == 13 and s.day == date(2026, 7, 2)
