"""기사 제목이 종목에 호재인지 악재인지 고르고, 영어 제목을 한국어로 옮긴다.

공개 모델 Gemma를 실행하는 컴퓨터 안에서 돌리므로 비용이 없고 기사 제목이 밖으로 나가지 않는다.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

PROMPTS = Path(__file__).parent / "prompts"
MOODS = {"A": "good", "B": "bad", "C": "neutral"}
LONGEST = 300  # 제목 자리에 본문이 온 기사 하나 때문에 모델의 입력 한도를 넘지 않게 자른다


class Model:
    def __init__(self, path: str | Path):
        from llama_cpp import Llama, LlamaGrammar

        self.llm = Llama(str(path), n_ctx=1024, n_threads=os.cpu_count(), verbose=False)
        self.choices = LlamaGrammar.from_string('root ::= "A" | "B" | "C"', verbose=False)
        self.prompts = {p.stem: p.read_text(encoding="utf-8").strip() for p in PROMPTS.glob("*.txt")}

    def _ask(self, prompt: str, text: str, **options) -> str:
        out = self.llm.create_chat_completion(
            [{"role": "system", "content": self.prompts[prompt]}, {"role": "user", "content": text}],
            temperature=0, **options)
        return out["choices"][0]["message"]["content"].strip()

    def mood(self, stock: str, title: str) -> str:
        return MOODS[self._ask("mood", f"종목: {stock}\n제목: {title[:LONGEST]}", max_tokens=1, grammar=self.choices)]

    def translate(self, stock: dict, title: str) -> str:
        return self._ask("translate", f"회사 표기: {stock['name_en']} = {stock['name']}\n제목: {title[:LONGEST]}",
                         max_tokens=100, stop=["\n"])


def fill(data: dict, model, budget: float, clock=time.monotonic) -> str:
    """아직 판정하지 않은 기사를 시간이 되는 만큼 처리한다. 남은 기사는 다음 갱신 때 이어서 한다."""
    end = clock() + budget
    stocks = data["stocks"].values()
    # 종목마다 가장 새 기사부터 번갈아 처리해 어느 종목도 뒤로 밀리지 않게 한다
    queue = [(rank, d, n) for d in stocks for rank, n in enumerate(d["news"])]
    queue.sort(key=lambda q: q[0])
    judged = translated = 0
    for _, stock, item in queue:
        if "mood" not in item and clock() < end:
            item["mood"] = model.mood(stock["name"], item["title"])
            judged += 1
    done = {n["title"]: n["ko"] for _, _, n in queue if "ko" in n}
    for _, stock, item in queue:
        if item["lang"] == "en" and "ko" not in item and clock() < end:
            item["ko"] = done.get(item["title"]) or model.translate(stock, item["title"])
            done[item["title"]] = item["ko"]
            translated += 1
    left = sum("mood" not in n or (n["lang"] == "en" and "ko" not in n) for _, _, n in queue)
    return f"판정 {judged}건, 번역 {translated}건" + (f", 다음으로 미룬 기사 {left}건" if left else "")
