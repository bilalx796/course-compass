"""Gemini on Vertex AI (docs/spec.md, AI pipeline → Model and client).

The only module that imports `google.genai`. It turns our `Message`/`ToolDecl` types into SDK
types and back, and every SDK failure into a `ProviderError` for `call_with_retry`.

- The SDK's own retries are off (it would retry 5 times); `call_with_retry` does one, after 2 s.
- A model turn is replayed from `raw` (its `candidate.content`) exactly as returned, because
  Gemini 3 rejects a later turn whose history drops the thought signatures on function-call parts.
"""

from __future__ import annotations

import time
from typing import Any, ClassVar

from google import genai
from google.genai import errors, types

from app.ai.client import (
    ChatTurn,
    JsonResult,
    Message,
    ModelUnavailable,
    ProviderError,
    ToolCall,
    ToolDecl,
    call_with_retry,
)

JSON_MAX_TOKENS = 16_384  # rule import
CHAT_MAX_TOKENS = 8_192  # advisor, per turn; thinking tokens count toward it
BLOCKED = {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION"}
BAD = {"MAX_TOKENS", "MALFORMED_FUNCTION_CALL", "MALFORMED_RESPONSE",
       "MISSING_THOUGHT_SIGNATURE", "UNEXPECTED_TOOL_CALL", "TOO_MANY_TOOL_CALLS"}


def _is_timeout(exc: BaseException) -> bool:
    # httpx/httpx2 timeouts, matched by name so this module needs no HTTP-client import.
    return any(c.__name__ in ("TimeoutException", "TimeoutError", "ReadTimeout")
               for c in type(exc).__mro__)


def _is_auth(exc: BaseException) -> bool:
    return any(c.__name__ in ("DefaultCredentialsError", "RefreshError", "TransportError")
               and c.__module__.startswith("google.auth") for c in type(exc).__mro__)


def _sdk_call(fn):  # noqa: ANN001, ANN202 - a thin wrapper
    try:
        return fn()
    except errors.APIError as exc:
        if exc.code == 504:  # DEADLINE_EXCEEDED: Vertex enforcing our own timeout, so not retried
            raise ProviderError(timeout=True, detail=str(exc)[:300]) from exc
        raise ProviderError(status=exc.code, detail=str(exc)[:300]) from exc
    except Exception as exc:  # anything else from the SDK or the network
        if _is_timeout(exc):
            raise ProviderError(timeout=True, detail=type(exc).__name__) from exc
        if _is_auth(exc):
            raise ProviderError(reason="auth", detail=type(exc).__name__) from exc
        raise ProviderError(status=503, detail=f"{type(exc).__name__}: {exc}"[:300]) from exc


def _usage(response: types.GenerateContentResponse) -> tuple[int | None, int | None]:
    u = response.usage_metadata
    if u is None:
        return None, None
    out = (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)
    return u.prompt_token_count, out


def _candidate(response: types.GenerateContentResponse) -> types.Candidate:
    feedback = response.prompt_feedback
    if feedback is not None and feedback.block_reason is not None:
        raise ModelUnavailable("blocked", str(feedback.block_reason))
    if not response.candidates:
        raise ModelUnavailable("bad_response", "no candidates")
    cand = response.candidates[0]
    reason = cand.finish_reason.value if cand.finish_reason is not None else None
    if reason in BLOCKED:
        raise ModelUnavailable("blocked", reason)
    if reason in BAD:
        raise ModelUnavailable("bad_response", reason)
    return cand


def _texts(content: types.Content | None) -> str:
    parts = content.parts if content and content.parts else []
    return "".join(p.text for p in parts if p.text and not p.thought)


class VertexModel:
    _shared: ClassVar[dict[tuple[str, str, str, str], VertexModel]] = {}

    def __init__(self, project: str, location: str, model: str, chat_thinking: str = "default",
                 client: Any | None = None, sleep=time.sleep):  # noqa: ANN001
        self.model = model
        # `chat` only (the advisor); "default" sends no thinking setting. The importer's
        # `generate_json` always uses the model default.
        self.chat_thinking = chat_thinking
        self.sleep = sleep
        self.client = client or genai.Client(
            vertexai=True, project=project, location=location,
            http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1)),
        )

    @classmethod
    def shared(cls, project: str, location: str, model: str,
               chat_thinking: str = "default") -> VertexModel:
        """The client is built once per process."""
        key = (project, location, model, chat_thinking)
        if key not in cls._shared:
            cls._shared[key] = cls(project, location, model, chat_thinking)
        return cls._shared[key]

    def _generate(self, contents: Any, config: types.GenerateContentConfig, retry: bool):
        start = time.monotonic()
        response = call_with_retry(
            lambda: _sdk_call(lambda: self.client.models.generate_content(
                model=self.model, contents=contents, config=config)),
            retry=retry, sleep=self.sleep,
        )
        return response, int((time.monotonic() - start) * 1000)

    # --- structured output ----------------------------------------------------------------

    def generate_json(self, *, system: str, user: str, schema: dict, timeout_s: float,
                      temperature: float, retry: bool = True) -> JsonResult:
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=JSON_MAX_TOKENS,
            response_mime_type="application/json",
            response_json_schema=schema,
            http_options=types.HttpOptions(timeout=int(timeout_s * 1000)),
        )
        response, latency = self._generate(user, config, retry)
        cand = _candidate(response)
        text = _texts(cand.content)
        if not text:
            raise ModelUnavailable("bad_response", "empty reply")
        tokens_in, tokens_out = _usage(response)
        return JsonResult(text=text, input_tokens=tokens_in, output_tokens=tokens_out,
                          latency_ms=latency, model_id=response.model_version or self.model)

    # --- tool calling ---------------------------------------------------------------------

    def chat(self, *, system: str, messages: list[Message], tools: list[ToolDecl],
             force_tool: str | None, timeout_s: float, temperature: float,
             retry: bool = True) -> ChatTurn:
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=CHAT_MAX_TOKENS,
            thinking_config=None if self.chat_thinking == "default" else
            types.ThinkingConfig(thinking_level=self.chat_thinking.upper()),
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t.name, description=t.description,
                                          parameters_json_schema=t.parameters)
                for t in tools
            ])] if tools else None,
            tool_config=types.ToolConfig(function_calling_config=types.FunctionCallingConfig(
                mode=types.FunctionCallingConfigMode.ANY, allowed_function_names=[force_tool],
            )) if force_tool else None,
            http_options=types.HttpOptions(timeout=int(timeout_s * 1000)),
        )
        response, latency = self._generate(to_contents(messages), config, retry)
        cand = _candidate(response)
        parts = cand.content.parts if cand.content and cand.content.parts else []
        calls = [ToolCall(name=p.function_call.name or "", args=dict(p.function_call.args or {}))
                 for p in parts if p.function_call is not None]
        tokens_in, tokens_out = _usage(response)
        return ChatTurn(text=_texts(cand.content), tool_calls=calls, raw=cand.content,
                        input_tokens=tokens_in, output_tokens=tokens_out, latency_ms=latency,
                        model_id=response.model_version or self.model)


def to_contents(messages: list[Message]) -> list[types.Content]:
    """Our history as SDK contents. A model turn with `raw` is sent exactly as returned."""
    out: list[types.Content] = []
    for m in messages:
        if m.role == "user":
            out.append(types.Content(role="user", parts=[types.Part(text=m.text)]))
        elif m.role == "model":
            if m.raw is not None:
                out.append(m.raw)
                continue
            parts = [types.Part(text=m.text)] if m.text else []
            parts += [types.Part(function_call=types.FunctionCall(name=c.name, args=c.args))
                      for c in m.tool_calls]
            out.append(types.Content(role="model", parts=parts))
        else:  # tool results, in the order of the calls
            out.append(types.Content(role="user", parts=[
                types.Part.from_function_response(name=r.name, response={"result": r.result})
                for r in m.tool_results
            ]))
    return out
