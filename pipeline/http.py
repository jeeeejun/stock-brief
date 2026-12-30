"""모든 데이터 출처가 함께 쓰는 HTTP 요청."""
from __future__ import annotations

import time
from urllib.parse import urlsplit

import requests

USER_AGENT = "stock-brief/1.0"


class SourceError(Exception):
    """출처에서 데이터를 받지 못함. 키가 섞일 수 있는 주소와 응답 본문은 담지 않는다."""

    def __init__(self, host: str, status: int | str):
        super().__init__(f"{host}: {status}")
        self.host = host
        self.status = status


def fetch(url: str, *, params=None, headers=None, tries: int = 3, timeout: int = 25,
          session=requests, sleep=time.sleep) -> requests.Response:
    host = urlsplit(url).netloc
    status: int | str = "연결 실패"
    for attempt in range(tries):
        if attempt:
            sleep(2 ** attempt)
        try:
            res = session.get(url, params=params, timeout=timeout,
                              headers={"User-Agent": USER_AGENT, **(headers or {})})
        except requests.RequestException as e:
            status = type(e).__name__
            continue
        if res.status_code == 200:
            return res
        status = res.status_code
        if status != 429 and status < 500:
            break
    raise SourceError(host, status) from None


def get_json(url: str, **kwargs):
    res = fetch(url, **kwargs)
    try:
        return res.json()
    except ValueError:
        raise SourceError(urlsplit(url).netloc, "JSON이 아닌 응답") from None
