"""Vision-language model adapters for the vision tier.

Each provider takes a VisionRequest (prompt, numbered screenshot, optional
reference crop) and returns which mark it picked. Tests and the offline
benchmark use MockProvider; ClaudeProvider and OllamaProvider make real calls.
"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

CHOICE_SCHEMA = {
    "type": "object",
    "properties": {
        "index": {"type": "integer", "description": "Number of the matching mark, or -1 if none match."},
        "confidence": {"type": "number", "description": "0 to 1."},
        "reason": {"type": "string", "description": "One short sentence."},
    },
    "required": ["index", "confidence", "reason"],
    "additionalProperties": False,
}


@dataclass
class VisionRequest:
    prompt: str
    screenshot_png: bytes
    reference_png: Optional[bytes]
    n_marks: int


@dataclass
class VisionChoice:
    index: int
    confidence: float
    reason: str = ""
    cost_usd: float = 0.0
    latency_ms: float = 0.0


class VisionProvider(Protocol):
    name: str

    def choose(self, request: VisionRequest) -> VisionChoice: ...


def _parse(text: str) -> VisionChoice:
    data = json.loads(text)
    return VisionChoice(index=int(data["index"]), confidence=float(data["confidence"]), reason=str(data.get("reason", "")))


class ClaudeProvider:
    """Claude through the Anthropic SDK, with structured JSON output.

    Uses server-side refusal fallbacks so a declined request is retried on a
    fallback model inside the same call; a final refusal counts as "no match".
    """

    name = "claude"
    # USD per million tokens (input, output) for cost reporting.
    PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}

    def __init__(self, model: str = "claude-opus-5-5", effort: str = "medium", client=None, max_tokens: int = 16000):
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self.client = client
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens

    @staticmethod
    def _image(png: bytes) -> dict:
        return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                             "data": base64.standard_b64encode(png).decode("ascii")}}

    def choose(self, request: VisionRequest) -> VisionChoice:
        content = []
        if request.reference_png:
            content += [{"type": "text", "text": "Reference: the element when the test last passed."},
                        self._image(request.reference_png)]
        content += [{"type": "text", "text": "Current page with numbered candidates."},
                    self._image(request.screenshot_png),
                    {"type": "text", "text": request.prompt}]
        t0 = time.perf_counter()
        resp = self.client.beta.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": CHOICE_SCHEMA}},
            messages=[{"role": "user", "content": content}],
        )
        latency = (time.perf_counter() - t0) * 1000
        price_in, price_out = self.PRICES.get(self.model, (0.0, 0.0))
        cost = (resp.usage.input_tokens * price_in + resp.usage.output_tokens * price_out) / 1e6
        if resp.stop_reason == "refusal":
            return VisionChoice(-1, 0.0, "model declined the request", cost, latency)
        if resp.stop_reason == "max_tokens":
            return VisionChoice(-1, 0.0, "model ran out of tokens before answering", cost, latency)
        text = next((b.text for b in resp.content if b.type == "text"), "")
        choice = _parse(text)
        choice.cost_usd, choice.latency_ms = cost, latency
        return choice


class OllamaProvider:
    """A local vision model served by Ollama (for example a Qwen-VL or LLaVA build)."""

    name = "ollama"

    def __init__(self, model: str = "qwen2.5vl:7b", host: str = "http://localhost:11434", timeout: float = 120.0):
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout

    def choose(self, request: VisionRequest) -> VisionChoice:
        import httpx

        images = [base64.b64encode(p).decode("ascii") for p in (request.reference_png, request.screenshot_png) if p]
        t0 = time.perf_counter()
        resp = httpx.post(
            f"{self.host}/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "format": CHOICE_SCHEMA,
                "options": {"temperature": 0},
                "messages": [{"role": "user", "content": request.prompt, "images": images}],
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        choice = _parse(resp.json()["message"]["content"])
        choice.latency_ms = (time.perf_counter() - t0) * 1000
        return choice


class MockProvider:
    """Deterministic stand-in for tests: answers with a fixed mark or a callable's result."""

    name = "mock"

    def __init__(self, answer: Callable[[VisionRequest], VisionChoice]):
        self.answer = answer
        self.requests = []

    @classmethod
    def fixed(cls, index: int, confidence: float = 0.9, reason: str = "mock") -> "MockProvider":
        return cls(lambda req: VisionChoice(index, confidence, reason))

    def choose(self, request: VisionRequest) -> VisionChoice:
        self.requests.append(request)
        return self.answer(request)
