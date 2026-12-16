"""Any endpoint speaking the OpenAI Chat Completions API: OpenAI, Azure-style gateways, OpenRouter,
Ollama, vLLM, LiteLLM, SUSE AI, Mistral, and so on."""
from __future__ import annotations

import json
from typing import AsyncIterator

from .. import net

from .base import EVENT_PREFIX, WHOLE, LLMError, LLMResponse, ToolCall, ToolSpec, post_json, stream_events


class OpenAICompatClient:
    def __init__(self, base_url: str, model: str, api_key: str = "", max_tokens: int | None = None,
                 temperature: float | None = None, private: bool = False):
        self.base_url = base_url.rstrip("/")
        self.model, self.api_key, self.private = model, api_key, private
        self.max_tokens, self.temperature = max_tokens, temperature
        self._token_field = "max_tokens"

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    @staticmethod
    def convert(system: str, messages: list[dict]) -> list[dict]:
        out: list[dict] = [{"role": "system", "content": system}]
        for m in messages:
            role = m["role"]
            if role == "user":
                out.append({"role": "user", "content": m["content"]})
            elif role == "event":
                out.append({"role": "user", "content": EVENT_PREFIX + m["content"]})
            elif role == "assistant":
                msg: dict = {"role": "assistant", "content": m.get("content") or None}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [
                        {"id": tc["id"], "type": "function",
                         "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])}}
                        for tc in m["tool_calls"]
                    ]
                elif msg["content"] is None:
                    msg["content"] = ""
                out.append(msg)
            elif role == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        return out

    def _payload(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> dict:
        payload: dict = {"model": self.model, "messages": self.convert(system, messages)}
        if tools:
            payload["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description,
                                                  "parameters": t.parameters}} for t in tools
            ]
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if self.max_tokens:
            payload[self._token_field] = self.max_tokens
        return payload

    @staticmethod
    def _calls(raw_calls: list[dict]) -> list[ToolCall]:
        calls = []
        for index, tc in enumerate(raw_calls):
            fn = tc.get("function") or {}
            raw = fn.get("arguments") or "{}"
            error = ""
            try:
                args = json.loads(raw) if isinstance(raw, str) else raw
                if not isinstance(args, dict):
                    raise ValueError("arguments are not an object")
            except ValueError as exc:
                args, error = {}, f"Tool arguments were not valid JSON ({exc}): {str(raw)[:200]}"
            calls.append(ToolCall(id=tc.get("id") or f"call_{index}", name=fn.get("name", ""), arguments=args, error=error))
        return calls

    @staticmethod
    def _text(content) -> str:
        if isinstance(content, list):  # some gateways return content parts
            return "".join(p.get("text", "") for p in content if isinstance(p, dict))
        return content or ""

    def _response(self, data: dict, url: str) -> LLMResponse:
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected response shape from {url}: {str(data)[:300]}") from exc
        return LLMResponse(text=self._text(message.get("content")), tool_calls=self._calls(message.get("tool_calls") or []),
                           stop_reason=choice.get("finish_reason") or "", usage=data.get("usage") or {})

    async def complete(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        payload = self._payload(system, messages, tools)
        url = f"{self.base_url}/chat/completions"
        try:
            data = await post_json(url, self._headers(), payload, private=self.private)
        except LLMError as exc:
            # Newer OpenAI models reject `max_tokens` in favour of `max_completion_tokens`.
            if self.max_tokens and "max_completion_tokens" in str(exc) and self._token_field == "max_tokens":
                self._token_field = "max_completion_tokens"
                payload.pop("max_tokens", None)
                payload[self._token_field] = self.max_tokens
                data = await post_json(url, self._headers(), payload, private=self.private)
            elif "HTTP 404" in str(exc) and not self.base_url.endswith("/v1"):
                raise LLMError(f"{exc}. Check the base URL: most OpenAI-compatible services expect it to end in /v1 "
                               f"(OpenRouter: https://openrouter.ai/api/v1), and this one is {self.base_url}", 404) from exc
            else:
                raise
        return self._response(data, url)

    async def stream(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> AsyncIterator[str | LLMResponse]:
        """The same reply as `complete`, with its text handed over piece by piece as the model writes it.

        Yields str for each piece of text and, last, the complete LLMResponse. A server that cannot stream (it
        rejects the request for one) is asked again the ordinary way, so the caller never has to care."""
        url = f"{self.base_url}/chat/completions"
        payload = {**self._payload(system, messages, tools), "stream": True, "stream_options": {"include_usage": True}}
        text: list[str] = []
        calls: dict[int, dict] = {}        # tool calls arrive in fragments, keyed by their index
        stop, usage, sent = "", {}, False
        try:
            async for event in stream_events(url, self._headers(), payload, private=self.private):
                if WHOLE in event:                               # not a stream after all
                    yield self._response(event[WHOLE], url)
                    return
                if event.get("error"):
                    error = event["error"]
                    raise LLMError(f"the model stopped with an error: {error.get('message', error) if isinstance(error, dict) else error}")
                usage = event.get("usage") or usage
                for choice in event.get("choices") or []:
                    delta = choice.get("delta") or {}
                    piece = self._text(delta.get("content"))
                    if piece:
                        text.append(piece)
                        sent = True
                        yield piece
                    for tc in delta.get("tool_calls") or []:
                        slot = calls.setdefault(tc.get("index", len(calls)), {"id": "", "function": {"name": "", "arguments": ""}})
                        fn = tc.get("function") or {}
                        slot["id"] = slot["id"] or tc.get("id") or ""
                        slot["function"]["name"] += fn.get("name") or ""
                        slot["function"]["arguments"] += fn.get("arguments") or ""
                    stop = choice.get("finish_reason") or stop
        except LLMError as exc:
            # Nothing shown yet and the request itself was refused: this endpoint may not stream, or it wants
            # another parameter name. `complete` knows those cases and reports what is really wrong.
            if sent or not any(f"HTTP {code}" in str(exc) for code in (400, 404, 405, 415, 422, 501)):
                raise
            yield await self.complete(system, messages, tools)
            return
        yield LLMResponse(text="".join(text), tool_calls=self._calls([calls[i] for i in sorted(calls)]),
                          stop_reason=stop, usage=usage)

    async def list_models(self) -> list[str]:
        async with net.client(self.private, timeout=15.0) as client:
            resp = await client.get(f"{self.base_url}/models", headers=self._headers())
        if resp.status_code != 200:
            raise LLMError(f"HTTP {resp.status_code} listing models: {resp.text[:300]}")
        return sorted(m["id"] for m in resp.json().get("data", []) if isinstance(m, dict) and "id" in m)
