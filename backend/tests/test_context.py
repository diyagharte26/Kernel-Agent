"""Long chats: what the model is sent, when it is summarised, and what happens when a provider fails."""
from __future__ import annotations

import pytest
from conftest import ALICE, OWNER, FakeLLM

from kernelagent import context
from kernelagent.llm import ChainClient, Link, LLMError, LLMResponse


def exchange(i: int, size: int = 12000) -> list[dict]:
    return [{"role": "user", "content": f"question {i}"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "name": "ssh_run", "arguments": {"command": "x"}}],
             "raw": {"kind": "anthropic", "content": [{"type": "thinking", "signature": f"SIG{i}"}]}},
            {"role": "tool", "tool_call_id": f"c{i}", "name": "ssh_run", "content": "o" * size, "meta": {}},
            {"role": "assistant", "content": f"answer {i}", "tool_calls": []}]


def numbered(messages: list[dict]) -> list[dict]:
    return [{**m, "mid": i} for i, m in enumerate(messages, 1)]


def complete(messages: list[dict]) -> bool:
    """Every tool result follows a reply that asked for it, and every call has its result."""
    asked = [c["id"] for m in messages for c in m.get("tool_calls") or []]
    return asked == [m["tool_call_id"] for m in messages if m["role"] == "tool"]


def test_what_is_sent_only_grows_until_a_summary_takes_the_place_of_the_older_part():
    history = numbered([m for i in range(6) for m in exchange(i)])
    before = context.view(history[:12], {})
    assert context.view(history, {})[:len(before)] == before and len(before) == 12

    chat = {"summary": "S", "summary_upto": 16, "compacted_at": 20}
    first = context.view(history[:20], chat)
    assert first[0]["role"] == "event" and first[0]["content"].endswith("S") and len(first) == 5 and complete(first)
    assert not any("raw" in m for m in first)                       # thinking blocks are only valid in the history they were made in
    later = context.view(history, chat)
    assert later[:5] == first and [bool(m.get("raw")) for m in later[5:]] == [False, True, False, False]


def test_the_cut_never_separates_a_call_from_its_result_and_keeps_the_request():
    history = numbered([m for i in range(10) for m in exchange(i)])
    at = context.cut(history, 0, 30_000)
    assert at and history[at]["role"] in ("user", "assistant") and complete(history[at:])
    assert context.cut(history[:2], 0, 30_000) is None               # nothing worth summarising
    # One long turn: the cut falls inside it, and the question it is about is still sent.
    long = numbered([{"role": "user", "content": "the question"}, *(m for i in range(8) for m in exchange(i)[1:3])])
    at = context.cut(long, 0, 20_000)
    sent = context.view(long, {"summary": "S", "summary_upto": long[at - 1]["mid"], "compacted_at": long[-1]["mid"]})
    assert sent[1]["content"] == "the question" and complete(sent[2:])


async def test_a_full_chat_is_summarised_once_and_stays_whole_for_the_operator(engine, llm):
    sid = engine.db.create_session()["id"]
    engine.db.add_messages(sid, [m for i in range(26) for m in exchange(i)])
    llm.script = ["## Goal\nKeep HA1 running", "the answer", "second answer"]
    events = [e async for e in engine.agent.run_turn(sid, "and now?", OWNER)]
    assert [e["kind"] for e in events if e["type"] == "event"] == ["compact"]
    summary_request, answer_request = llm.requests
    assert summary_request["tools"] == [] and "question 0" in summary_request["messages"][0]["content"]
    assert "Keep HA1 running" in answer_request["messages"][0]["content"] and "[Sent" in answer_request["messages"][-1]["content"]
    assert sum(len(str(m["content"])) for m in answer_request["messages"]) < 150_000 and complete(answer_request["messages"])
    assert len(engine.db.get_messages(sid)) == 26 * 4 + 2            # nothing is deleted
    [e async for e in engine.agent.run_turn(sid, "more", OWNER)]
    assert len(llm.requests) == 3                                    # no new summary: the prefix stays as it was
    assert llm.requests[2]["messages"][:len(answer_request["messages"])] == answer_request["messages"]


async def test_the_next_summary_continues_the_one_before_and_a_failing_model_does_not_lose_the_thread():
    client = FakeLLM(["updated"])
    assert await context.summarise(client, "old summary", numbered(exchange(1))) == "updated"
    assert "# Summary so far\nold summary" in client.requests[0]["messages"][0]["content"]

    class Down:
        async def complete(self, *_):
            raise LLMError("HTTP 500", 500)

    text = await context.summarise(Down(), "old summary", numbered(exchange(1)))
    assert "old summary" in text and "question 1" in text


async def test_a_window_smaller_than_assumed_is_found_out_and_the_request_repeated(engine, llm):
    sid = engine.db.create_session()["id"]
    engine.db.add_messages(sid, [m for i in range(8) for m in exchange(i)])

    def too_long(_request):
        raise LLMError("HTTP 400: this model's maximum context length is 8192 tokens", 400)

    llm.script = [too_long, "summary", "fits now"]
    events = [e async for e in engine.agent.run_turn(sid, "status?", OWNER)]
    assert events[-1]["type"] == "done" and engine.db.get_messages(sid)[-1]["content"] == "fits now"
    assert engine.db.get_session(sid)["summary"] == "summary"


async def test_cutting_a_chat_back_behind_its_summary_drops_the_summary(engine):
    sid = engine.db.create_session()["id"]
    ids = engine.db.add_messages(sid, exchange(1) + exchange(2))
    engine.db.set_summary(sid, "S", ids[3], ids[-1])
    engine.db.truncate_messages(sid, ids[5])
    assert engine.db.get_session(sid)["summary"] == "S"
    engine.db.truncate_messages(sid, ids[0])
    assert engine.db.get_session(sid)["summary_upto"] == 0


# ── providers ──────────────────────────────────────────────────────────────

class Failing:
    def __init__(self, error: LLMError, after: str = ""):
        self.error, self.after, self.calls = error, after, 0

    async def complete(self, *_):
        self.calls += 1
        raise self.error

    async def stream(self, *_):
        self.calls += 1
        if self.after:
            yield self.after
        raise self.error


async def drain(client) -> list:
    return [part async for part in client.stream("s", [], [])]


@pytest.mark.parametrize("status,message", [(401, "bad key"), (402, "Insufficient credits"), (429, "slow down"), (503, "overloaded"), (404, "no such model"), (None, "cannot reach x")])
async def test_the_next_provider_answers_when_the_first_cannot(status, message):
    first, second = Failing(LLMError(message, status)), FakeLLM(["from two", "again"])
    chain = ChainClient([Link("one", lambda: first), Link("two", lambda: second, 32_000)])
    assert (await drain(chain))[-1].text == "from two"
    [notice] = chain.notices()
    assert notice.startswith("one did not answer") and "two answers instead" in notice and chain.notices() == []
    assert chain.context_tokens == 32_000 and (await drain(chain))[-1].text == "again" and first.calls == 1        # stays with it


async def test_no_other_provider_is_asked_when_the_request_is_wrong_or_text_was_shown():
    for broken in (Failing(LLMError("invalid tool schema", 400)), Failing(LLMError("stopped arriving"), after="Half an ans")):
        second = FakeLLM(["never"])
        with pytest.raises(LLMError):
            await drain(ChainClient([Link("one", lambda b=broken: b), Link("two", lambda: second)]))
        assert second.requests == []


async def test_a_switch_is_shown_in_the_chat_and_recorded(engine):
    engine.agent.llm_factory = lambda: ChainClient([Link("Main", lambda: Failing(LLMError("HTTP 402", 402))), Link("Spare", lambda: FakeLLM(["ok"]))])
    sid = engine.db.create_session()["id"]
    events = [e async for e in engine.agent.run_turn(sid, "hi", OWNER)]
    assert any(e["type"] == "event" and e["kind"] == "provider" and "Spare answers instead" in e["text"] for e in events)
    assert "llm.failover" in [a["action"] for a in engine.db.list_audit()]


def test_the_chain_is_the_default_provider_and_the_ones_marked_as_fallback(engine):
    for name, fallback in (("a", False), ("b", False), ("c", True)):
        engine.db.upsert_provider(None, {"name": name, "kind": "openai", "base_url": "http://x", "model": "m", "fallback": fallback})
    assert [p["name"] for p in engine.db.provider_chain()] == ["a", "c"]
    engine.db.set_default_provider(engine.db.list_providers()[1]["id"])
    assert [p["name"] for p in engine.db.provider_chain()] == ["b", "c"]


async def test_the_review_after_a_turn_only_learns_and_skips_suspicious_turns(settings, ssh):
    from kernelagent.app import build_engine
    settings.auto_learn = True
    client = FakeLLM([[("ssh_run", {"hosts": ["web1"], "command": "uptime"}),
                       ("memory_save", {"operations": [{"op": "add", "text": "SID is HA1"}]})], "done"])
    engine = build_engine(settings, executor=ssh, llm_factory=lambda: client)
    engine.learner.schedule(None, [{"role": "user", "content": "x"}], OWNER)
    await engine.learner.drain()
    assert set(client.requests[0]["tools"]) <= {"incident_save", "skill_save", "memory_save"}
    assert "SID is HA1" in engine.memory.read() and ssh.calls == []      # only the learning tools ran
    engine.learner.schedule(None, [{"role": "tool", "name": "ssh_run", "content": "x", "meta": {"suspicious": ["y"]}}], ALICE)
    await engine.learner.drain()
    assert len(client.requests) == 2                                 # a turn with suspicious output is not learned from
    engine.close()


def test_replies_keep_their_form():
    assert LLMResponse(text="x").raw is None
