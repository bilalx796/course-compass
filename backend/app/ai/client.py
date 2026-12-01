"""The one model interface (docs/spec.md, AI pipeline → Model and client).

All model calls go through a `ModelClient`. Nothing here imports a model SDK: `vertex.py` does,
and it is imported only when `MODEL_PROVIDER=vertex`. Every failure is a `ModelUnavailable`, so
callers handle exactly one exception.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from app.config import Settings, get_settings

Reason = Literal["timeout", "rate_limited", "server_error", "auth", "blocked", "bad_response"]
RETRY_DELAY_S = 2.0


class ModelUnavailable(Exception):
    def __init__(self, reason: Reason, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason: Reason = reason
        self.detail = detail


@dataclass(frozen=True)
class JsonResult:
    text: str  # raw text; the caller parses and validates it
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    model_id: str


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass(frozen=True)
class ChatTurn:
    text: str  # may be empty
    tool_calls: list[ToolCall]
    raw: Any  # opaque provider state, replayed unchanged (Gemini thought signatures)
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int
    model_id: str


@dataclass(frozen=True)
class ToolResult:
    name: str
    result: Any


@dataclass(frozen=True)
class Message:
    role: Literal["user", "model", "tool"]
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)
    raw: Any = None  # set on `model` messages made from a ChatTurn

    @classmethod
    def from_turn(cls, turn: ChatTurn) -> Message:
        return cls(role="model", text=turn.text, tool_calls=turn.tool_calls, raw=turn.raw)


@dataclass(frozen=True)
class ToolDecl:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema from the tool's Pydantic argument model


class ModelClient(Protocol):
    def generate_json(self, *, system: str, user: str, schema: dict, timeout_s: float,
                      temperature: float, retry: bool = True) -> JsonResult: ...

    def chat(self, *, system: str, messages: list[Message], tools: list[ToolDecl],
             force_tool: str | None, timeout_s: float, temperature: float,
             retry: bool = True) -> ChatTurn: ...


# --- retries --------------------------------------------------------------------------------


class ProviderError(Exception):
    """A provider's failure before it is mapped to a `ModelUnavailable` reason."""

    def __init__(self, *, status: int | None = None, timeout: bool = False,
                 reason: Reason | None = None, detail: str = ""):
        super().__init__(detail or (f"HTTP {status}" if status else "provider error"))
        self.status, self.timeout, self.reason, self.detail = status, timeout, reason, detail

    @property
    def retryable(self) -> bool:
        return not self.timeout and self.status is not None and (
            self.status == 429 or 500 <= self.status < 600
        )

    def unavailable(self) -> ModelUnavailable:
        if self.timeout:
            return ModelUnavailable("timeout", self.detail)
        if self.reason is not None:
            return ModelUnavailable(self.reason, self.detail)
        if self.status == 429:
            return ModelUnavailable("rate_limited", self.detail)
        if self.status is not None and 500 <= self.status < 600:
            return ModelUnavailable("server_error", self.detail)
        if self.status in (401, 403):
            return ModelUnavailable("auth", self.detail)
        return ModelUnavailable("bad_response", self.detail)


def call_with_retry[T](call: Callable[[], T], *, retry: bool = True,
                       sleep: Callable[[float], None] = time.sleep) -> T:
    """One retry after 2 s on HTTP 429 or 5xx; never on a timeout (it would double the wait).

    `retry=False` lets a caller with a deadline (the advisor) skip the retry.
    """
    try:
        return call()
    except ProviderError as first:
        if not (retry and first.retryable):
            raise first.unavailable() from first
    sleep(RETRY_DELAY_S)
    try:
        return call()
    except ProviderError as second:
        raise second.unavailable() from second


# --- choosing the provider ------------------------------------------------------------------


def get_client(settings: Settings | None = None) -> ModelClient:
    """`MODEL_PROVIDER`: `mock` (the default, never spends credit) or `vertex`."""
    settings = settings or get_settings()
    if settings.model_provider == "vertex":
        from app.ai.vertex import VertexModel  # the only SDK import, loaded only here

        if not settings.google_cloud_project:
            raise ModelUnavailable("auth", "GOOGLE_CLOUD_PROJECT is not set")
        return VertexModel.shared(settings.google_cloud_project, settings.gemini_location,
                                  settings.gemini_model, settings.advisor_thinking_level)
    if settings.model_provider == "mock":
        from app.ai.mock import MockModel

        return MockModel()
    raise ValueError(f"MODEL_PROVIDER must be 'mock' or 'vertex', not {settings.model_provider!r}")
