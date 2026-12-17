"""Shared pieces: paths and the OpenAI JSON call with cost tracking."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RESULTS = ROOT / "results"

# USD per 1M tokens (input, output)
PRICES = {
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
}


@dataclass
class Call:
    data: dict
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int


class LLM:
    def __init__(self, client=None):
        if client is None:
            from openai import OpenAI

            client = OpenAI()
        self.client = client

    def json(self, model: str, system: str, user: str, temperature: float = 0.0, seed: int | None = None) -> Call:
        start = time.perf_counter()
        kwargs = {"seed": seed} if seed is not None else {}
        resp = self.client.chat.completions.create(
            model=model, temperature=temperature, response_format={"type": "json_object"},
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], **kwargs,
        )
        ms = int((time.perf_counter() - start) * 1000)
        u = resp.usage
        p_in, p_out = PRICES.get(model, (0.0, 0.0))
        cost = (u.prompt_tokens * p_in + u.completion_tokens * p_out) / 1_000_000
        try:
            data = json.loads(resp.choices[0].message.content or "{}")
        except json.JSONDecodeError:
            data = {}
        return Call(data, u.prompt_tokens, u.completion_tokens, cost, ms)


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
