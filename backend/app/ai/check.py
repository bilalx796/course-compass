"""`python -m app.ai.check`: the first live model run (docs/spec.md, AI pipeline → First live model
run). Run it on the VM with `MODEL_PROVIDER=vertex` and paste its output into the MR.

Steps 1–3 and 5 are here. Step 1 will use the loose import schema and the illustrative example
once the importer lands; step 4 (a real advisor question) comes with the advisor. Until then it
uses a tiny schema and a dummy tool, which is enough to prove structured output, the tool round trip
with thought signatures replayed from `raw`, and forced tool calls.
"""

from __future__ import annotations

import json
import sys

from app.ai.client import Message, ModelUnavailable, ToolDecl, ToolResult, get_client
from app.config import get_settings

SCHEMA = {"type": "object", "properties": {"code": {"type": "string"},
                                            "credits": {"type": "integer"}},
          "required": ["code", "credits"]}
TOOL = ToolDecl(name="lookup_course", description="Look up a course's credits by its code.",
                parameters={"type": "object", "properties": {"code": {"type": "string"}},
                            "required": ["code"]})
ANSWER = ToolDecl(name="submit_answer", description="Give the final answer.",
                  parameters={"type": "object", "properties": {"text": {"type": "string"}},
                              "required": ["text"]})
SYSTEM = "You are a test harness. Follow the user's request exactly."


def main() -> int:
    settings = get_settings()
    if settings.model_provider != "vertex":
        print("Set MODEL_PROVIDER=vertex (and GOOGLE_CLOUD_PROJECT) to run the live check.")
        return 2
    client = get_client(settings)
    print(f"model={settings.gemini_model} location={settings.gemini_location}")
    ok = True
    try:
        # 1. Structured output.
        r = client.generate_json(system=SYSTEM, user="Return code 'COMP SCI 577' with 4 credits.",
                                 schema=SCHEMA, timeout_s=120, temperature=0)
        data = json.loads(r.text)
        print(f"1 generate_json: {data} valid={set(data) >= {'code', 'credits'}} "
              f"latency={r.latency_ms}ms model_id={r.model_id}")

        # 2. Full tool round trip, replaying the first turn from raw.
        history = [Message(role="user", text="How many credits is COMP SCI 577? Use the tool.")]
        t1 = client.chat(system=SYSTEM, messages=history, tools=[TOOL], force_tool=None,
                         timeout_s=20, temperature=0.2)
        print(f"2a chat: tool_calls={[(c.name, c.args) for c in t1.tool_calls]} "
              f"latency={t1.latency_ms}ms")
        if not t1.tool_calls:
            print("2a FAILED: no tool call came back")
            return 1
        history += [Message.from_turn(t1), Message(role="tool", tool_results=[
            ToolResult(name=c.name, result={"credits": 4}) for c in t1.tool_calls])]
        t2 = client.chat(system=SYSTEM, messages=history, tools=[TOOL], force_tool=None,
                         timeout_s=20, temperature=0.2)
        print(f"2b chat after replay: text={t2.text[:80]!r} latency={t2.latency_ms}ms")

        # 3. Forced tool call.
        t3 = client.chat(system=SYSTEM, messages=[Message(role="user", text="Say hello.")],
                         tools=[ANSWER], force_tool="submit_answer", timeout_s=20, temperature=0.2)
        forced = [c.name for c in t3.tool_calls] == ["submit_answer"]
        ok = ok and forced
        print(f"3 force_tool: calls={[c.name for c in t3.tool_calls]} ok={forced} "
              f"latency={t3.latency_ms}ms")
    except ModelUnavailable as exc:
        print(f"FAILED: ModelUnavailable({exc.reason}) {exc.detail}")
        return 1
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
