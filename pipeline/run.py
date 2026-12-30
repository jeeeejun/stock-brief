"""한 번 실행할 때 하는 일: 이전 결과를 받아 새 데이터를 더하고, 비밀번호로 잠가 배포 폴더에 쓴다.

기록은 공개 저장소의 Actions 화면에 남으므로 개수와 상태만 적고 키와 내용은 적지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import traceback
from base64 import b64decode
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import crypto, demo, judge, notify, update
from .http import SourceError, get_json
from .sources.alpaca import Alpaca
from .sources.rss import KST

HERE = Path(__file__).parent
ROOT = HERE.parent
MODEL = ROOT / "model.gguf"
JUDGE_SECONDS = 600


class Skip(Exception):
    """이 단계에 필요한 키나 파일이 없음."""


def load(name: str):
    return json.loads((HERE / "config" / f"{name}.json").read_text(encoding="utf-8"))


def note(level: str, title: str, text: str) -> None:
    print(f"::{level} title={title}::{text}", flush=True)


def previous(url: str | None, password: str) -> tuple[dict | None, bytes | None]:
    """지금 배포된 결과와 salt. 받지 못했을 때 새로 시작하면 지난 기록이 지워지므로 멈춘다."""
    if not url:
        return None, None
    try:
        box = get_json(f"{url.rstrip('/')}/data.json", params={"t": int(time.time())})
    except SourceError as e:
        if e.status == 404:
            return None, None
        raise SystemExit(f"::error title=이전 결과::받지 못해 이번 갱신을 건너뛰어요 ({e})") from None
    try:
        return crypto.unlock(box, password), b64decode(box["salt"])
    except crypto.WrongPassword:
        note("warning", "이전 결과", "비밀번호가 바뀌어 새로 시작해요")
        return None, None


def step(data: dict, name: str, title: str, now: datetime, work) -> None:
    """출처 하나를 갱신한다. 실패해도 이전 값을 두고 다음 출처로 넘어간다."""
    try:
        text = work()
    except Skip as e:
        data["sources"].setdefault(name, {})["error"] = str(e)
        note("notice", title, f"건너뛰었어요 ({e})")
    except SourceError as e:
        data["sources"].setdefault(name, {})["error"] = str(e)
        note("warning", title, f"받지 못했어요 ({e})")
    except Exception:
        traceback.print_exc()
        data["sources"].setdefault(name, {})["error"] = "처리 중 오류"
        note("warning", title, "처리 중 오류가 났어요")
    else:
        data["sources"][name] = {"at": update.iso(now), "note": text}
        note("notice", title, text)


def refresh(data: dict, cfg: dict, env, now: datetime) -> None:
    def key(*names: str) -> list[str]:
        values = [env.get(n, "").strip() for n in names]
        if not all(values):
            raise Skip("키 없음")
        return values

    def alpaca() -> Alpaca:
        return Alpaca(*key("ALPACA_KEY_ID", "ALPACA_SECRET_KEY"))

    def judged() -> str:
        if not MODEL.exists():
            raise Skip("판정 모델 없음")
        return judge.fill(data, judge.Model(MODEL), JUDGE_SECONDS)

    step(data, "flow", "자금 흐름", now, lambda: update.flows(data, cfg, load("sp500")["sectors"], alpaca(), now))
    step(data, "news", "한국어 뉴스", now, lambda: update.korean_news(data, cfg, load("feeds"), now))
    step(data, "news_en", "영어 뉴스", now, lambda: update.english_news(data, cfg, alpaca(), now))
    step(data, "analyst", "목표주가·의견", now, lambda: update.analysts(data, *key("ALPHAVANTAGE_KEY"), now))
    if env.get("FMP_KEY"):
        step(data, "range", "예상 범위", now, lambda: update.ranges(data, *key("FMP_KEY"), now))
    step(data, "judge", "뉴스 판정·번역", now, judged)


def snapshot(data: dict, now: datetime) -> dict:
    """나중에 쓸 하루치 기록. 뉴스는 최근 24시간 것만 담는다."""
    since = update.iso(now - timedelta(hours=24))
    stocks = {s: {**d, "news": [n for n in d["news"] if n["at"] >= since]} for s, d in data["stocks"].items()}
    return {**data, "stocks": stocks}


def write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def main(argv=None, env=os.environ, now: datetime | None = None) -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--out", type=Path, default=ROOT / "out")
    args.add_argument("--demo", action="store_true", help="키 없이 샘플 데이터로 만든다")
    args = args.parse_args(argv)
    now = now or datetime.now(timezone.utc)

    password = env.get("SITE_PASSWORD", "").strip()
    if len(password) < 10:
        sys.exit("::error title=SITE_PASSWORD::저장소 Settings → Secrets에 10자 이상으로 저장해 주세요. "
                 "잠그지 않은 데이터는 배포하지 않아요")

    cfg = load("us")
    salt = None
    if args.demo:
        data = demo.build(cfg, now)
    else:
        prev, salt = previous(env.get("SITE_URL"), password)
        data = update.frame(cfg, prev)
        refresh(data, cfg, env, now)
    data["updated"] = update.iso(now)
    data["summary"] = notify.summary(data["sectors"])

    shutil.rmtree(args.out, ignore_errors=True)
    if not args.demo and notify.due(data, now):
        today = str(now.astimezone(KST).date())
        write(args.out / "alert.json", notify.compose(data, now))
        session = data["session"] or {}
        data["alert"] = {"date": today, "session": session.get("day") if session.get("closed") else None}
        write(args.out / "daily" / f"{today}.json", crypto.lock(snapshot(data, now), password, salt))
    shutil.copytree(ROOT / "site", args.out / "site")
    write(args.out / "site" / "data.json", crypto.lock(data, password, salt))


if __name__ == "__main__":
    main()
