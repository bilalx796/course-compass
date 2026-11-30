"""The default model: replays a script (docs/spec.md, AI pipeline → Model and client).

With no script (the app under `docker compose` without credentials), every call raises
`ModelUnavailable("auth")`, so people see the fallback UI, never fake answers.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.ai.client import ChatTurn, JsonResult, Message, ModelUnavailable, ToolDecl

ScriptItem = JsonResult | ChatTurn | ModelUnavailable


class MockModel:
    def __init__(self, script: Iterable[ScriptItem] | None = None):
        self.script: list[ScriptItem] | None = list(script) if script is not None else None
        self.calls: list[dict[str, Any]] = []  # every call's arguments, for tests to inspect

    def _next(self, kind: type, call: dict[str, Any]) -> Any:
        self.calls.append(call)
        if self.script is None:
            raise ModelUnavailable("auth", "MODEL_PROVIDER=mock has no script")
        if not self.script:
            raise AssertionError("the mock model's script ran out")
        item = self.script.pop(0)
        if isinstance(item, ModelUnavailable):
            raise item
        if not isinstance(item, kind):
            raise AssertionError(f"script item {item!r} is not a {kind.__name__}")
        return item

    def generate_json(self, *, system: str, user: str, schema: dict, timeout_s: float,
                      temperature: float, retry: bool = True) -> JsonResult:
        return self._next(JsonResult, {"method": "generate_json", "system": system, "user": user,
                                       "schema": schema, "timeout_s": timeout_s,
                                       "temperature": temperature, "retry": retry})

    def chat(self, *, system: str, messages: list[Message], tools: list[ToolDecl],
             force_tool: str | None, timeout_s: float, temperature: float,
             retry: bool = True) -> ChatTurn:
        return self._next(ChatTurn, {"method": "chat", "system": system,
                                     "messages": list(messages), "tools": list(tools),
                                     "force_tool": force_tool, "timeout_s": timeout_s,
                                     "temperature": temperature, "retry": retry})
