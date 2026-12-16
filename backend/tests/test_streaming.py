"""Answers that arrive piece by piece: the event stream, both model clients, and the agent loop."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

import kernelagent.llm.anthropic as anthropic_mod
import kernelagent.llm.base as base
import kernelagent.llm.openai_compat as openai_mod
from kernelagent.llm import LLMError, LLMResponse, ToolSpec
from kernelagent.llm.anthropic import AnthropicClient
from kernelagent.llm.openai_compat import OpenAICompatClient
from conftest import OWNER

TOOLS = [ToolSpec("ssh_run", "run", {"type": "object", "properties": {}})]
ASK = [{"role": "user", "content": "hi"}]


def events_of(*events):
    async def fake(url, headers, payload, **_):
        fake.payloads.append(payload)
        for event in events:
            if isinstance(event, Exception):
                raise event
            yield event
    fake.payloads = []
    return fake


async def drain(stream):
    parts = [part async for part in stream]
    return [p for p in parts if isinstance(p, str)], parts[-1]


def sse(*events) -> bytes:
    return "".join(f"event: x\ndata: {json.dumps(e)}\n\n" for e in events).encode() + b": keep-alive\n\ndata: [DONE]\n\n"


async def test_the_event_stream_retries_until_the_reply_starts_and_reports_what_it_cannot_read(monkeypatch):
    replies = [httpx.Response(529, text="overloaded"),
               httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse({"n": 1}, {"n": 2})),
               httpx.Response(200, json={"whole": True}),
               httpx.Response(401, text="bad key")]
    real, naps = httpx.AsyncClient, []

    async def nap(seconds):
        naps.append(seconds)

    monkeypatch.setattr(base.net, "client", lambda private=False, **kw: real(transport=httpx.MockTransport(lambda request: replies.pop(0)), **kw))
    monkeypatch.setattr(base.asyncio, "sleep", nap)
    assert [e async for e in base.stream_events("http://x/v1", {}, {})] == [{"n": 1}, {"n": 2}]      # after one retry
    assert naps == [1.0]
    assert [e async for e in base.stream_events("http://x/v1", {}, {})] == [{base.WHOLE: {"whole": True}}]
    with pytest.raises(LLMError, match="HTTP 401"):
        [e async for e in base.stream_events("http://x/v1", {}, {})]


async def test_an_openai_compatible_reply_is_put_together_from_its_fragments(monkeypatch):
    fake = events_of(
        {"choices": [{"delta": {"role": "assistant", "content": "Checking "}}]},
        {"choices": [{"delta": {"content": "the cluster."}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_a", "function": {"name": "ssh_run", "arguments": '{"hosts": ["n1"],'}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": ' "command": "uptime"}'}},
                                               {"index": 1, "function": {"name": "ssh_run", "arguments": "{not json"}}]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 4}})
    monkeypatch.setattr(openai_mod, "stream_events", fake)
    pieces, reply = await drain(OpenAICompatClient("http://x/v1", "m", max_tokens=500).stream("sys", ASK, TOOLS))
    assert pieces == ["Checking ", "the cluster."] and reply.text == "Checking the cluster."
    assert fake.payloads[0]["stream"] is True and fake.payloads[0]["max_tokens"] == 500
    first, second = reply.tool_calls
    assert (first.id, first.arguments, first.error) == ("call_a", {"hosts": ["n1"], "command": "uptime"}, "")
    assert second.id == "call_1" and second.arguments == {} and "not valid JSON" in second.error
    assert reply.stop_reason == "tool_calls" and reply.usage == {"prompt_tokens": 9, "completion_tokens": 4}


async def test_an_endpoint_that_cannot_stream_is_asked_the_ordinary_way(monkeypatch):
    whole = {"choices": [{"message": {"content": "plain"}, "finish_reason": "stop"}]}

    async def post(url, headers, payload, private=False):
        assert "stream" not in payload
        return whole

    monkeypatch.setattr(openai_mod, "post_json", post)
    monkeypatch.setattr(openai_mod, "stream_events", events_of(LLMError("HTTP 400 from x: stream is not supported")))
    assert (await drain(OpenAICompatClient("http://x/v1", "m").stream("sys", ASK, [])))[1].text == "plain"
    monkeypatch.setattr(openai_mod, "stream_events", events_of({base.WHOLE: whole}))      # or it answers in one piece
    assert (await drain(OpenAICompatClient("http://x/v1", "m").stream("sys", ASK, [])))[1].text == "plain"
    # A failure that is not about streaming is reported, and so is one that comes after text was shown.
    monkeypatch.setattr(openai_mod, "stream_events", events_of(LLMError("HTTP 401 from x: bad key")))
    with pytest.raises(LLMError, match="401"):
        await drain(OpenAICompatClient("http://x/v1", "m").stream("sys", ASK, []))
    monkeypatch.setattr(openai_mod, "stream_events", events_of({"choices": [{"delta": {"content": "half"}}]}, {"error": {"message": "upstream died"}}))
    with pytest.raises(LLMError, match="upstream died"):
        await drain(OpenAICompatClient("http://x/v1", "m").stream("sys", ASK, []))


async def test_a_claude_reply_is_rebuilt_block_for_block_from_the_stream(monkeypatch):
    fake = events_of(
        {"type": "message_start", "message": {"model": "claude-opus-5-5", "usage": {"input_tokens": 20, "cache_read_input_tokens": 100}}},
        {"type": "ping"},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sig-1"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Looking at "}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "node1."}},
        {"type": "content_block_stop", "index": 1},
        {"type": "content_block_start", "index": 2, "content_block": {"type": "tool_use", "id": "toolu_1", "name": "ssh_run", "input": {}}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": '{"hosts": ["node1"], "comm'}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": 'and": "uptime"}'}},
        {"type": "content_block_stop", "index": 2},
        {"type": "something_new", "index": 9},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 31}},
        {"type": "message_stop"})
    monkeypatch.setattr(anthropic_mod, "stream_events", fake)
    pieces, reply = await drain(AnthropicClient("", "claude-opus-5-5", "k").stream("sys", ASK, TOOLS))
    assert pieces == ["Looking at ", "node1."] and reply.text == "Looking at node1." and reply.stop_reason == "tool_use"
    assert fake.payloads[0]["stream"] is True and fake.payloads[0]["messages"][-1]["content"][-1]["cache_control"]
    assert [(c.id, c.name, c.arguments, c.error) for c in reply.tool_calls] == [("toolu_1", "ssh_run", {"hosts": ["node1"], "command": "uptime"}, "")]
    assert reply.usage == {"input_tokens": 20, "cache_read_input_tokens": 100, "output_tokens": 31}
    # What is stored for replay is exactly what a request without streaming would have returned.
    assert reply.raw == {"kind": "anthropic", "model": "claude-opus-5-5", "content": [
        {"type": "thinking", "thinking": "", "signature": "sig-1"},
        {"type": "text", "text": "Looking at node1."},
        {"type": "tool_use", "id": "toolu_1", "name": "ssh_run", "input": {"hosts": ["node1"], "command": "uptime"}}]}


async def test_a_claude_stream_that_fails_refuses_or_is_cut_off_is_reported(monkeypatch):
    start = {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}
    half = {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "half"}}
    monkeypatch.setattr(anthropic_mod, "stream_events", events_of(start, half, {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}))
    with pytest.raises(LLMError, match="Overloaded"):
        await drain(AnthropicClient("", "m", "k").stream("sys", ASK, []))

    monkeypatch.setattr(anthropic_mod, "stream_events", events_of(
        start, half, {"type": "message_delta", "delta": {"stop_reason": "refusal", "stop_details": {"category": "cyber"}}}))
    reply = (await drain(AnthropicClient("", "m", "k").stream("sys", ASK, [])))[1]
    assert "declined" in reply.text and "cyber" in reply.text and reply.raw is None

    monkeypatch.setattr(anthropic_mod, "stream_events", events_of(
        {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "t1", "name": "ssh_run", "input": {}}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"hosts": ["n'}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "max_tokens"}}))
    reply = (await drain(AnthropicClient("", "m", "k").stream("sys", ASK, TOOLS)))[1]
    assert reply.tool_calls[0].error and reply.tool_calls[0].arguments == {} and reply.raw is None

    # Thinking blocks the API no longer accepts: asked again without them, as long as nothing was shown yet.
    calls = []

    async def fussy(url, headers, payload, **_):
        calls.append(payload)
        if len(calls) == 1:
            raise LLMError("HTTP 400 from x: Invalid `signature` in `thinking` block")
        yield start
        yield half

    monkeypatch.setattr(anthropic_mod, "stream_events", fussy)
    client = AnthropicClient("", "m", "k")
    assert (await drain(client.stream("sys", ASK, [])))[0] == ["half"] and len(calls) == 2 and client._keep_thinking is False


class StreamingLLM:
    """Hands over each scripted reply in pieces, like a model that streams."""

    def __init__(self, script):
        self.script, self.requests, self.closed = list(script), [], 0

    async def stream(self, system, messages, tools):
        self.requests.append(messages)
        item = self.script.pop(0)
        try:
            if isinstance(item, Exception):
                yield "Partial "
                raise item
            if isinstance(item, LLMResponse):
                yield item
                return
            for word in item.split(" "):
                await asyncio.sleep(0)
                yield word + " "
            yield LLMResponse(text=item)
        finally:
            self.closed += 1

    async def complete(self, system, messages, tools):
        raise AssertionError("a client that can stream is not asked for the whole reply at once")


async def test_the_agent_passes_text_on_as_it_is_written(engine):
    from kernelagent.llm import ToolCall
    llm = StreamingLLM([LLMResponse(text="", tool_calls=[ToolCall("c1", "list_hosts", {})]), "All three hosts are up"])
    engine.agent.llm_factory = lambda: llm
    sid = engine.db.create_session()["id"]
    events = [e async for e in engine.agent.run_turn(sid, "status?", OWNER)]
    assert [e["type"] for e in events] == ["start", "tool_call", "tool_result", "delta", "delta", "delta", "delta", "delta", "text", "done"]
    assert "".join(e["text"] for e in events if e["type"] == "delta").strip() == "All three hosts are up"
    assert events[-2]["text"] == "All three hosts are up"                       # the complete text settles what was streamed
    assert [m["role"] for m in engine.db.get_messages(sid)] == ["user", "assistant", "tool", "assistant"]


async def test_an_answer_that_is_cut_short_is_kept_as_far_as_it_got(engine):
    llm = StreamingLLM(["one two three four", LLMError("the reply stopped arriving")])
    engine.agent.llm_factory = lambda: llm
    sid = engine.db.create_session()["id"]
    turn = engine.agent.run_turn(sid, "count", OWNER)                                  # the operator presses Stop after two words
    seen = []
    async for event in turn:
        seen.append(event)
        if [e["type"] for e in seen].count("delta") == 2:
            break
    await turn.aclose()
    assert llm.closed == 1                                                      # the connection to the model is let go
    assert [(m["role"], m["content"]) for m in engine.db.get_messages(sid)] == [("user", "count"), ("assistant", "one two ")]
    assert not engine.agent.busy(sid)

    events = [e async for e in engine.agent.run_turn(sid, "again", OWNER)]            # and when the model's connection breaks
    assert [e["type"] for e in events] == ["start", "delta", "error"] and "stopped arriving" in events[-1]["message"]
    assert engine.db.get_messages(sid)[-1]["content"] == "Partial "


async def test_an_operator_message_carries_the_time_it_was_sent_and_never_changes_afterwards(engine, llm, monkeypatch):
    """The model needs the time of day to ask a metrics system for "the last hour". The time is stored with the
    message, so an earlier message reads the same in every later request (which is what providers cache on)."""
    from kernelagent import agent as agent_module, context
    llm.script = ["one", "two"]
    sid = engine.db.create_session()["id"]
    monkeypatch.setattr(agent_module, "clock", lambda: "2026-12-12 10:45 UTC; 16:15 IST engine local time")
    [e async for e in engine.agent.run_turn(sid, "cpu over the last hour?", OWNER)]
    monkeypatch.setattr(agent_module, "clock", lambda: "2026-12-12 11:30 UTC; 17:00 IST engine local time")
    [e async for e in engine.agent.run_turn(sid, "and now?", OWNER)]
    first, second = (r["messages"] for r in llm.requests[-2:])
    assert first[0]["content"] == "cpu over the last hour?\n\n[Sent 2026-12-12 10:45 UTC; 16:15 IST engine local time]"
    assert second[:len(first)] == first and second[-1]["content"].endswith("[Sent 2026-12-12 11:30 UTC; 17:00 IST engine local time]")
    assert all("at" not in m for m in second)
    # What the operator typed is stored and shown as typed. A message from before this existed is sent as it is.
    assert engine.db.get_messages(sid)[0]["content"] == "cpu over the last hour?"
    assert context.sent({"role": "user", "content": "old", "mid": 1}) == {"role": "user", "content": "old"}
