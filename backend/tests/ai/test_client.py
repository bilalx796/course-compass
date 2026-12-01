"""AI client tests (docs/spec.md, AI pipeline → AI tests): retries, the mock, the Vertex wrapper
against a fake SDK client, and the one-SDK-import rule. No test calls a real model."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from google.genai import errors, types

from app.ai.client import (
    ChatTurn,
    JsonResult,
    Message,
    ModelUnavailable,
    ProviderError,
    ToolCall,
    ToolDecl,
    ToolResult,
    call_with_retry,
    get_client,
)
from app.ai.mock import MockModel
from app.ai.vertex import VertexModel, to_contents
from app.config import Settings

APP = Path(__file__).resolve().parents[2] / "app"


def settings(provider: str, project: str = "") -> Settings:
    return Settings(app_env="dev", public_host="", model_provider=provider, mysql_host="x",
                    mysql_port=3306, mysql_user="x", mysql_password="", mysql_database="x",
                    google_cloud_project=project)


# --- Client retries -------------------------------------------------------------------------


class Calls:
    def __init__(self, *outcomes):
        self.outcomes, self.n, self.slept = list(outcomes), 0, []

    def __call__(self):
        self.n += 1
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def test_503_then_success_retries_once_after_two_seconds():
    call = Calls(ProviderError(status=503), "ok")
    assert call_with_retry(call, sleep=call.slept.append) == "ok"
    assert (call.n, call.slept) == (2, [2.0])


@pytest.mark.parametrize(("status", "reason"), [(503, "server_error"), (429, "rate_limited")])
def test_retryable_twice_is_unavailable(status, reason):
    call = Calls(ProviderError(status=status), ProviderError(status=status))
    with pytest.raises(ModelUnavailable) as exc:
        call_with_retry(call, sleep=call.slept.append)
    assert (exc.value.reason, call.n) == (reason, 2)


@pytest.mark.parametrize(
    ("error", "reason"),
    [(ProviderError(timeout=True), "timeout"), (ProviderError(status=403), "auth"),
     (ProviderError(status=400), "bad_response"), (ProviderError(reason="auth"), "auth")],
)
def test_no_retry_on_timeout_or_client_errors(error, reason):
    call = Calls(error, "never")
    with pytest.raises(ModelUnavailable) as exc:
        call_with_retry(call, sleep=call.slept.append)
    assert (exc.value.reason, call.n, call.slept) == (reason, 1, [])


def test_retry_false_skips_the_retry():
    call = Calls(ProviderError(status=503), "ok")
    with pytest.raises(ModelUnavailable):
        call_with_retry(call, retry=False, sleep=call.slept.append)
    assert call.n == 1


# --- Mock -----------------------------------------------------------------------------------


def test_mock_with_no_script_is_always_unavailable():
    m = MockModel()
    with pytest.raises(ModelUnavailable) as a:
        m.generate_json(system="s", user="u", schema={}, timeout_s=1, temperature=0)
    with pytest.raises(ModelUnavailable) as b:
        m.chat(system="s", messages=[], tools=[], force_tool=None, timeout_s=1, temperature=0)
    assert a.value.reason == b.value.reason == "auth"


def test_mock_replays_its_script_and_records_calls():
    j = JsonResult(text="{}", input_tokens=1, output_tokens=2, latency_ms=3, model_id="mock")
    m = MockModel([ModelUnavailable("timeout"), j])
    with pytest.raises(ModelUnavailable):
        m.generate_json(system="s", user="first", schema={}, timeout_s=1, temperature=0)
    assert m.generate_json(system="s", user="second", schema={}, timeout_s=1, temperature=0) is j
    assert [c["user"] for c in m.calls] == ["first", "second"]
    with pytest.raises(AssertionError):
        m.generate_json(system="s", user="third", schema={}, timeout_s=1, temperature=0)


def test_get_client_defaults_to_the_mock():
    assert isinstance(get_client(settings("mock")), MockModel)
    with pytest.raises(ModelUnavailable):
        get_client(settings("vertex"))  # no GOOGLE_CLOUD_PROJECT: never a half-set-up client
    with pytest.raises(ValueError):
        get_client(settings("openai"))


# --- Only one SDK import --------------------------------------------------------------------

SDK_MODULES = ("google.genai", "vertexai", "google.cloud.aiplatform", "google.generativeai")


def _imports_sdk(path: Path) -> bool:
    for n in ast.walk(ast.parse(path.read_text())):
        names = []
        if isinstance(n, ast.Import):
            names = [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom) and n.module:
            names = [n.module] + [f"{n.module}.{a.name}" for a in n.names]
        if any(x == m or x.startswith(m + ".") for x in names for m in SDK_MODULES):
            return True
    return False


def test_only_vertex_imports_the_model_sdk():
    importers = {p.relative_to(APP).as_posix() for p in APP.rglob("*.py") if _imports_sdk(p)}
    assert importers == {"ai/vertex.py"}


# --- Vertex wrapper, against a fake SDK client ----------------------------------------------


class FakeModels:
    def __init__(self, outcomes):
        self.outcomes, self.requests = list(outcomes), []

    def generate_content(self, **kw):
        self.requests.append(kw)
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


class FakeClient:
    def __init__(self, *outcomes):
        self.models = FakeModels(outcomes)


class TimeoutException(Exception):
    """Stands in for httpx.TimeoutException, which vertex.py recognizes by name."""


def response(*parts: types.Part, finish: str = "STOP") -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=list(parts)),
                                    finish_reason=types.FinishReason(finish))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=10, candidates_token_count=5, thoughts_token_count=7),
        model_version="gemini-3.8-flash-001",
    )


def vertex(*outcomes, thinking: str = "low") -> tuple[VertexModel, FakeClient, list[float]]:
    slept: list[float] = []
    fake = FakeClient(*outcomes)
    return VertexModel("p", "global", "gemini-3.8-flash", thinking, client=fake,
                       sleep=slept.append), fake, slept


def api_error(code: int) -> errors.APIError:
    return errors.APIError(code, {"error": {"code": code, "message": "illustrative",
                                            "status": "UNAVAILABLE"}})


def gen(model: VertexModel) -> JsonResult:
    return model.generate_json(system="s", user="u", schema={"type": "object"}, timeout_s=120,
                               temperature=0)


def test_vertex_json_result_and_request_settings():
    model, fake, _ = vertex(response(types.Part(text='{"ok": true}')))
    r = gen(model)
    assert (r.text, r.input_tokens, r.output_tokens, r.model_id) == (
        '{"ok": true}', 10, 12, "gemini-3.8-flash-001")
    config = fake.models.requests[0]["config"]
    assert config.max_output_tokens == 16_384 and config.temperature == 0
    assert config.response_mime_type == "application/json"
    assert config.http_options.timeout == 120_000  # milliseconds
    assert config.thinking_config is None  # the importer keeps the default thinking


def test_vertex_retries_a_503_once():
    model, fake, slept = vertex(api_error(503), response(types.Part(text="{}")))
    assert gen(model).text == "{}"
    assert (len(fake.models.requests), slept) == (2, [2.0])


def test_vertex_timeout_is_not_retried():
    model, fake, slept = vertex(TimeoutException("read timed out"), "never")
    with pytest.raises(ModelUnavailable) as exc:
        gen(model)
    assert (exc.value.reason, len(fake.models.requests), slept) == ("timeout", 1, [])


def test_vertex_504_deadline_is_a_timeout_not_retried():
    model, fake, slept = vertex(api_error(504), "never")
    with pytest.raises(ModelUnavailable) as exc:
        gen(model)
    assert (exc.value.reason, len(fake.models.requests), slept) == ("timeout", 1, [])


@pytest.mark.parametrize(("finish", "reason"), [("MAX_TOKENS", "bad_response"),
                                                ("SAFETY", "blocked")])
def test_vertex_finish_reasons(finish, reason):
    model, _, _ = vertex(response(types.Part(text="{"), finish=finish))
    with pytest.raises(ModelUnavailable) as exc:
        gen(model)
    assert exc.value.reason == reason


def test_vertex_chat_tool_calls_force_tool_and_raw_replay():
    call_part = types.Part(function_call=types.FunctionCall(name="lookup", args={"code": "X 1"}),
                           thought_signature=b"opaque-signature")
    model, fake, _ = vertex(response(call_part), response(types.Part(text="Done.")))
    tool = ToolDecl(name="lookup", description="d", parameters={"type": "object"})
    first = model.chat(system="s", messages=[Message(role="user", text="q")], tools=[tool],
                       force_tool="lookup", timeout_s=20, temperature=0.2)
    assert first.tool_calls == [ToolCall(name="lookup", args={"code": "X 1"})]
    cfg = fake.models.requests[0]["config"]
    assert cfg.tool_config.function_calling_config.mode == types.FunctionCallingConfigMode.ANY
    assert cfg.tool_config.function_calling_config.allowed_function_names == ["lookup"]
    assert cfg.max_output_tokens == 8_192
    assert cfg.thinking_config.thinking_level == types.ThinkingLevel.LOW

    history = [Message(role="user", text="q"), Message.from_turn(first),
               Message(role="tool", tool_results=[ToolResult(name="lookup", result={"c": 3})])]
    second = model.chat(system="s", messages=history, tools=[tool], force_tool=None,
                        timeout_s=20, temperature=0.2)
    assert second.text == "Done."
    sent = fake.models.requests[1]["contents"]
    assert sent[1] is first.raw  # replayed exactly, thought signature included
    assert sent[1].parts[0].thought_signature == b"opaque-signature"
    assert sent[2].parts[0].function_response.response == {"result": {"c": 3}}


def test_to_contents_rebuilds_a_model_turn_without_raw():
    turn = ChatTurn(text="hi", tool_calls=[ToolCall("t", {})], raw=None, input_tokens=None,
                    output_tokens=None, latency_ms=0, model_id="m")
    content = to_contents([Message.from_turn(turn)])[0]
    assert content.role == "model" and content.parts[1].function_call.name == "t"


# --- Advisor thinking level -------------------------------------------------------------------


@pytest.mark.parametrize("level", ["minimal", "low", "medium", "high"])
def test_vertex_chat_sends_the_configured_thinking_level(level):
    model, fake, _ = vertex(response(types.Part(text="ok")), thinking=level)
    model.chat(system="s", messages=[Message(role="user", text="q")], tools=[], force_tool=None,
               timeout_s=20, temperature=0.2)
    assert fake.models.requests[0]["config"].thinking_config.thinking_level == level.upper()


def test_vertex_chat_default_thinking_sends_no_setting():
    model, fake, _ = vertex(response(types.Part(text="ok")), thinking="default")
    model.chat(system="s", messages=[Message(role="user", text="q")], tools=[], force_tool=None,
               timeout_s=20, temperature=0.2)
    assert fake.models.requests[0]["config"].thinking_config is None


def test_thinking_level_setting(monkeypatch):
    monkeypatch.delenv("ADVISOR_THINKING_LEVEL", raising=False)
    assert Settings.from_env().advisor_thinking_level == "low"
    monkeypatch.setenv("ADVISOR_THINKING_LEVEL", " Medium ")
    assert Settings.from_env().advisor_thinking_level == "medium"
    monkeypatch.setenv("ADVISOR_THINKING_LEVEL", "mediun")
    with pytest.raises(ValueError, match="ADVISOR_THINKING_LEVEL"):
        Settings.from_env()
