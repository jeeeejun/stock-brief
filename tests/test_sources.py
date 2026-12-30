from datetime import datetime, timezone

import pytest
import requests

from pipeline import http
from pipeline.sources import alphavantage, fmp, rss
from pipeline.sources.alpaca import ET, Alpaca


class Reply:
    def __init__(self, status=200, body=None, content=b""):
        self.status_code, self.body, self.content = status, body, content

    def json(self):
        if self.body is None:
            raise ValueError
        return self.body


class Web:
    """정해 둔 응답을 차례로 준다."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), 0

    def get(self, url, **kwargs):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_fetch_retries_busy_server_then_succeeds():
    web = Web(Reply(503), requests.ConnectionError("secret-key"), Reply(200, {"ok": 1}))
    assert http.get_json("https://x.test/a", session=web, sleep=lambda s: None) == {"ok": 1}


def test_fetch_gives_up_at_once_on_bad_key_and_hides_the_url():
    web = Web(Reply(401))
    with pytest.raises(http.SourceError) as e:
        http.fetch("https://x.test/a?apikey=secret", session=web, sleep=lambda s: None)
    assert web.calls == 1 and e.value.status == 401 and "secret" not in str(e.value)


def test_alpaca_bars_follow_pages_and_split_symbols():
    seen = []

    def get(url, params, headers):
        seen.append((params["symbols"].count(",") + 1, params.get("page_token")))
        first = params["symbols"].split(",")[0]
        if "page_token" not in params and first == "S0":
            return {"bars": {first: [1]}, "next_page_token": "p2"}
        return {"bars": {first: [2]}, "next_page_token": None}

    at = datetime(2026, 12, 29, 9, 30, tzinfo=ET)
    out = Alpaca("k", "s", get=get).bars([f"S{i}" for i in range(250)], "15Min", at, at)
    assert seen == [(200, None), (200, "p2"), (50, None)]
    assert out == {"S0": [1, 2], "S200": [2]}


def test_alpaca_news_skips_roundups_and_unsafe_links():
    rows = [{"headline": " Good ", "url": "https://b.test/1", "source": "benzinga", "symbols": ["WELL"],
             "created_at": "2026-12-29T21:00:00Z"},
            {"headline": "Roundup", "url": "https://b.test/2", "symbols": ["A", "B", "C", "D"], "created_at": "2026-12-29T21:00:00Z"},
            {"headline": "Bad link", "url": "javascript:alert(1)", "symbols": ["WELL"], "created_at": "2026-12-29T21:00:00Z"}]
    out = Alpaca("k", "s", get=lambda *a, **k: {"news": rows}).news("WELL", datetime.now(timezone.utc))
    assert out == [{"title": "Good", "url": "https://b.test/1", "press": "Benzinga", "lang": "en",
                    "at": "2026-12-29T21:00:00+00:00"}]


FEED = """<?xml version="1.0" encoding="utf-8"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>
<item><title><![CDATA[구글 &amp;quot;해킹&amp;quot;  소식]]></title><link>https://a.test/1</link><pubDate>{}</pubDate></item>
<item><title>날짜 없음</title><link>https://a.test/2</link></item>
<item><title>이상한 링크</title><link>javascript:alert(1)</link><pubDate>2026-12-30 08:00:00</pubDate></item>
</channel></rss>"""


@pytest.mark.parametrize("text", ["Wed, 30 Dec 2026 08:27:37 +0900", "Wed,30 Dec 2026 08:27:37 +0900", "2026-12-30 08:27:37",
                                  "Wed, 30 Dec 2026 08:27:37 +09:00", "Tue, 29 Dec 2026 23:27:37 +0000"])
def test_rss_reads_every_date_style_as_the_same_moment(text):
    out = rss.parse(FEED.format(text).encode(), "신문")
    assert out == [{"title": '구글 "해킹" 소식', "url": "https://a.test/1", "press": "신문", "lang": "ko",
                    "at": "2026-12-29T23:27:37+00:00"}]


def test_rss_one_broken_feed_does_not_stop_the_rest():
    def get(url, **kwargs):
        if "down" in url:
            raise http.SourceError("down", 503)
        return Reply(content=b"<html>" if "broken" in url else FEED.format("2026-12-30 08:27:37").encode())

    items, failed = rss.articles([{"press": "정상", "urls": ["https://ok"]}, {"press": "고장", "urls": ["https://broken"]},
                                  {"press": "중단", "urls": ["https://down"]}], get=get)
    assert [i["press"] for i in items] == ["정상"] and failed == ["고장", "중단"]


OVERVIEW = {"Symbol": "NVDA", "AnalystTargetPrice": "200.5", "AnalystRatingStrongBuy": "10", "AnalystRatingBuy": "40",
            "AnalystRatingHold": "5", "AnalystRatingSell": "-", "AnalystRatingStrongSell": "None"}
BURST = {"Information": "Please consider spreading out your free API requests more sparingly (1 request per second). ... (25 requests per day)"}
DAILY = {"Information": "our standard API rate limit is 25 requests per day."}


def analyst(*replies):
    replies = list(replies)
    return alphavantage.analyst("BRK.B", "key", get=lambda *a, **k: replies.pop(0), sleep=lambda s: None)


def test_analyst_numbers_and_missing_values():
    assert analyst(OVERVIEW) == {"target": 200.5, "strong_buy": 10, "buy": 40, "hold": 5, "sell": 0, "strong_sell": 0}
    assert analyst({}) is None
    assert analyst({"Symbol": "X", "AnalystTargetPrice": "None"}) is None


def test_analyst_waits_out_the_per_second_limit_but_stops_at_the_daily_one():
    assert analyst(BURST, OVERVIEW)["target"] == 200.5
    with pytest.raises(alphavantage.RateLimited):
        analyst(DAILY)


def test_analyst_wrong_key_is_an_error_not_missing_data():
    with pytest.raises(http.SourceError) as e:
        analyst({"Error Message": "the parameter apikey is invalid or missing. secret"})
    assert not isinstance(e.value, alphavantage.RateLimited) and "secret" not in str(e.value)


def test_price_range_free_plan_gap_is_not_an_error():
    def denied(*a, **k):
        raise http.SourceError("fmp", 402)

    assert fmp.price_range("WELL", "key", get=denied) is None
    row = {"targetLow": 1, "targetMedian": 2, "targetHigh": 3}
    assert fmp.price_range("NVDA", "key", get=lambda *a, **k: [row]) == {"low": 1, "median": 2, "high": 3}
