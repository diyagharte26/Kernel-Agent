"""Anthropic Messages API (native tool use)."""
from __future__ import annotations

import json
from typing import AsyncIterator

from .. import net

from .base import EVENT_PREFIX, WHOLE, LLMError, LLMResponse, ToolCall, ToolSpec, post_json, stream_events

API_VERSION = "2023-06-01"
DEFAULT_MAX_TOKENS = 16000   # thinking counts toward max_tokens on current models, so leave it room
REPLAYED = {"text", "thinking", "redacted_thinking", "tool_use"}
THINKING = {"thinking", "redacted_thinking"}


class AnthropicClient:
    def __init__(self, base_url: str, model: str, api_key: str, max_tokens: int | None = None,
                 temperature: float | None = None, private: bool = False):
        base = (base_url or "https://api.anthropic.com").rstrip("/")
        self.base_url = base[:-3] if base.endswith("/v1") else base
        self.model, self.api_key, self.private = model, api_key, private
        self.max_tokens, self.temperature = max_tokens or DEFAULT_MAX_TOKENS, temperature
        self._keep_thinking = True

    def _headers(self) -> dict:
        return {"x-api-key": self.api_key, "anthropic-version": API_VERSION, "content-type": "application/json"}

    @staticmethod
    def convert(messages: list[dict], keep_thinking: bool = True) -> list[dict]:
        """Neutral history to Messages format: tool results become user blocks, same-role turns merge.

        A reply that came from Claude is replayed block for block (thinking included, unmodified). Replies from
        other providers, and every reply when keep_thinking is false, are rebuilt from text and tool calls.
        """
        out: list[dict] = []

        def push(role: str, blocks: list[dict]) -> None:
            if not blocks:
                return
            if out and out[-1]["role"] == role:
                out[-1]["content"].extend(blocks)
            else:
                out.append({"role": role, "content": list(blocks)})

        for m in messages:
            role = m["role"]
            if role in ("user", "event"):
                text = m["content"] if role == "user" else EVENT_PREFIX + m["content"]
                push("user", [{"type": "text", "text": text or "(empty)"}])
            elif role == "assistant":
                raw = m.get("raw") or {}
                if raw.get("kind") == "anthropic" and isinstance(raw.get("content"), list):
                    kept = [b for b in raw["content"] if isinstance(b, dict) and b.get("type") in REPLAYED
                            and (keep_thinking or b["type"] not in THINKING)
                            and not (b["type"] == "text" and not (b.get("text") or "").strip())]
                    if any(b["type"] not in THINKING for b in kept):
                        push("assistant", kept)
                        continue
                blocks: list[dict] = []
                if (m.get("content") or "").strip():
                    blocks.append({"type": "text", "text": m["content"]})
                for tc in m.get("tool_calls") or []:
                    blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["arguments"]})
                push("assistant", blocks)
            elif role == "tool":
                push("user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"],
                               "content": m["content"] or "(no output)"}])
        return out

    def _payload(self, system: str, tools: list[ToolSpec]) -> dict:
        payload: dict = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            # The system prompt and tool list are identical on every turn: mark them cacheable.
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        }
        if tools:
            payload["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.parameters}
                                for t in tools]
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        return payload

    def _thinking_refused(self, exc: LLMError) -> bool:
        """Thinking blocks are signed against the conversation that produced them. If the history was trimmed,
        or the system prompt or tool list changed since, the API may reject them: the documented recovery is to
        resend without any thinking blocks. True when that is what happened and it has not been tried yet."""
        if self._keep_thinking and "HTTP 400" in str(exc) and "thinking" in str(exc):
            self._keep_thinking = False
            return True
        return False

    async def complete(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        payload, url = self._payload(system, tools), f"{self.base_url}/v1/messages"
        try:
            data = await post_json(url, self._headers(), {**payload, "messages": self._messages(messages)}, private=self.private)
        except LLMError as exc:
            if not self._thinking_refused(exc):
                raise
            data = await post_json(url, self._headers(), {**payload, "messages": self._messages(messages)}, private=self.private)
        return self._response(data)

    async def stream(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> AsyncIterator[str | LLMResponse]:
        """The same reply as `complete`, with its text handed over piece by piece as Claude writes it: str for
        each piece and, last, the complete LLMResponse. The message is rebuilt from the stream's events block
        for block, so what is stored and replayed (thinking and its signature included) is what a plain request
        would have returned."""
        payload, url = {**self._payload(system, tools), "stream": True}, f"{self.base_url}/v1/messages"
        for _ in range(2):
            data: dict = {"content": [], "usage": {}}
            partial: dict[int, str] = {}          # tool input arrives as fragments of JSON text, per block
            broken: set[int] = set()
            sent = False
            try:
                async for event in stream_events(url, self._headers(), {**payload, "messages": self._messages(messages)}, private=self.private):
                    if WHOLE in event:                           # a gateway that does not stream
                        yield self._response(event[WHOLE])
                        return
                    kind, blocks = event.get("type"), data["content"]
                    if kind == "message_start":
                        message = event.get("message") or {}
                        data["model"] = message.get("model")
                        data["usage"].update(message.get("usage") or {})
                    elif kind == "content_block_start":
                        index = event.get("index", len(blocks))
                        while len(blocks) <= index:
                            blocks.append({})
                        blocks[index] = dict(event.get("content_block") or {})
                    elif kind == "content_block_delta":
                        index, delta = event.get("index", -1), event.get("delta") or {}
                        if not 0 <= index < len(blocks):
                            continue
                        block, what = blocks[index], delta.get("type")
                        if what == "text_delta":
                            block["text"] = block.get("text", "") + delta.get("text", "")
                            if delta.get("text"):
                                sent = True
                                yield delta["text"]
                        elif what == "thinking_delta":
                            block["thinking"] = block.get("thinking", "") + delta.get("thinking", "")
                        elif what == "signature_delta":
                            block["signature"] = block.get("signature", "") + delta.get("signature", "")
                        elif what == "input_json_delta":
                            partial[index] = partial.get(index, "") + delta.get("partial_json", "")
                        elif what == "citations_delta" and delta.get("citation"):
                            block.setdefault("citations", []).append(delta["citation"])
                    elif kind == "content_block_stop":
                        index = event.get("index", -1)
                        if index in partial and 0 <= index < len(blocks):
                            try:
                                parsed = json.loads(partial[index]) if partial[index].strip() else {}
                            except ValueError:
                                parsed = None
                            if isinstance(parsed, dict):
                                blocks[index]["input"] = parsed
                            else:
                                broken.add(index)
                    elif kind == "message_delta":
                        delta = event.get("delta") or {}
                        data["stop_reason"] = delta.get("stop_reason") or data.get("stop_reason")
                        data["stop_details"] = delta.get("stop_details") or data.get("stop_details")
                        data["usage"].update(event.get("usage") or {})
                    elif kind == "error":
                        error = event.get("error") or {}
                        raise LLMError(f"the model stopped with an error: {error.get('message') or error.get('type') or error}")
            except LLMError as exc:
                if not sent and self._thinking_refused(exc):
                    continue
                raise
            yield self._response(data, broken)
            return

    def _response(self, data: dict, broken: set[int] | frozenset = frozenset()) -> LLMResponse:
        """A Messages API reply in the engine's neutral form. `broken` holds the positions of tool-use blocks
        whose input did not arrive as valid JSON (only possible when the reply was streamed)."""
        content = [b for b in data.get("content") or [] if isinstance(b, dict)]
        stop = data.get("stop_reason") or ""
        text, calls = [], []
        for index, block in enumerate(data.get("content") or []):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                text.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                args = block.get("input")
                calls.append(ToolCall(id=block["id"], name=block["name"], arguments=args if isinstance(args, dict) else {},
                                      error="The input of this tool call did not arrive as valid JSON." if index in broken else ""))
        usage = data.get("usage") or {}
        if stop == "refusal":
            # A safety classifier (or the model) declined: HTTP 200 with empty or partial content. Nothing here
            # is safe to act on or replay, so report it as plain text.
            category = (data.get("stop_details") or {}).get("category")
            note = "The model declined this request" + (f" (category: {category})" if category else "") + \
                   ". Rephrase it, or switch to another provider in Settings."
            return LLMResponse(text=note, stop_reason=stop, usage=usage)
        if stop == "max_tokens":
            if calls:
                calls[-1].error = "The response was cut off at max_tokens before this tool call was complete."
            elif not "".join(text).strip():
                text = ["(The reply was cut off at the output limit before any answer was written. "
                        "Raise 'Max output tokens' for this provider in Settings.)"]
        # A reply with a tool call that did not arrive whole is rebuilt from text and calls when it is replayed.
        raw = None if broken else {"kind": "anthropic", "model": data.get("model") or self.model, "content": content}
        return LLMResponse(text="".join(text), tool_calls=calls, stop_reason=stop, usage=usage, raw=raw)

    def _messages(self, messages: list[dict]) -> list[dict]:
        out = self.convert(messages, self._keep_thinking)
        if out and out[-1]["role"] == "user":
            # Cache the conversation so far as well: each tool round resends all of it.
            last = out[-1]["content"][-1] = dict(out[-1]["content"][-1])
            last["cache_control"] = {"type": "ephemeral"}
        return out

    async def list_models(self) -> list[str]:
        async with net.client(self.private, timeout=15.0) as client:
            resp = await client.get(f"{self.base_url}/v1/models", headers=self._headers(), params={"limit": 100})
        if resp.status_code != 200:
            raise LLMError(f"HTTP {resp.status_code} listing models: {resp.text[:300]}")
        return [m["id"] for m in resp.json().get("data", []) if isinstance(m, dict) and "id" in m]
