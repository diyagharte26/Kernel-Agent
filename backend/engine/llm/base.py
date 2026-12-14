"""Provider-neutral message and tool types.

Conversation history is stored in one neutral shape and converted per provider:

    {"role": "user", "content": str}
    {"role": "assistant", "content": str, "tool_calls": [{"id", "name", "arguments": dict}], "raw"?: dict}
    {"role": "tool", "tool_call_id": str, "name": str, "content": str}
    {"role": "event", "content": str}     # engine notices (e.g. a remediation finished); sent as user text
"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import AsyncIterator, Protocol

import httpx

from .. import net

EVENT_PREFIX = "[SysPilot engine event - not typed by the operator]\n"


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict
    error: str = ""  # set when the provider returned arguments that were not valid JSON


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = ""
    usage: dict = field(default_factory=dict)
    # Provider-native form of this reply, stored with the message and replayed verbatim to the same kind of
    # provider. Claude's thinking blocks live here: they must go back unmodified or the model loses its reasoning.
    raw: dict | None = None


class LLMError(Exception):
    """A model call that failed. `kind` says what would help: another provider, a shorter history, or a person."""

    def __init__(self, message: str, status: int | None = None, kind: str = ""):
        super().__init__(message)
        self.status = status
        self.kind = kind or classify_failure(message, status)


_TOO_LONG = re.compile(r"context.{0,20}(length|window|limit)|maximum context|too many tokens|prompt is too long|"
                       r"input.{0,20}too long|max_position|reduce the length", re.I)


def classify_failure(message: str, status: int | None) -> str:
    """auth, billing, rate_limit, overloaded, context, unreachable, missing, or request (this request is refused as it is)."""
    if _TOO_LONG.search(message) and status in (400, 413, 422, 500, None):
        return "context"
    if status in (401, 403):
        return "auth"
    if status == 402 or re.search(r"insufficient.{0,10}(credit|quota|balance)|billing", message, re.I):
        return "billing"
    if status == 429:
        return "rate_limit"
    if status is None:
        return "unreachable"
    if status == 404:
        return "missing"
    return "overloaded" if status >= 500 or status in (408, 409) else "request"


# Another provider can answer in these cases. A request that is refused as malformed would be refused there too.
FAILOVER = {"auth", "billing", "rate_limit", "overloaded", "unreachable", "missing"}


class LLMClient(Protocol):
    async def complete(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse: ...
    async def list_models(self) -> list[str]: ...
    # Optional: `stream(system, messages, tools)`, an async iterator that yields the answer's text piece by piece
    # (str) and, last, the same LLMResponse `complete` would have returned. The agent uses it when it is there.


RETRYABLE = {408, 409, 429, 500, 502, 503, 504, 529}


async def post_json(url: str, headers: dict, payload: dict, timeout: float = 300.0, attempts: int = 4,
                    private: bool = False) -> dict:
    """POST with bounded retries on overload/rate-limit responses and transport errors."""
    last, status = "", None
    async with net.client(private, timeout=httpx.Timeout(timeout, connect=15.0)) as client:
        for attempt in range(attempts):
            try:
                resp = await client.post(url, headers=headers, json=payload)
            except httpx.HTTPError as exc:
                last, status = f"cannot reach {url}: {exc.__class__.__name__}: {exc}", None
            else:
                if resp.status_code < 300:
                    try:
                        return resp.json()
                    except ValueError as exc:
                        raise LLMError(f"{url} returned a non-JSON response") from exc
                last, status = f"HTTP {resp.status_code} from {url}: {resp.text[:600]}", resp.status_code
                if resp.status_code not in RETRYABLE:
                    raise LLMError(last, status)
                retry_after = resp.headers.get("retry-after", "")
                if retry_after.replace(".", "", 1).isdigit():
                    await asyncio.sleep(min(float(retry_after), 30.0))
                    continue
            if attempt < attempts - 1:
                await asyncio.sleep(min(2.0 ** attempt, 20.0))
    raise LLMError(last, status)


WHOLE = "__whole__"     # key under which stream_events hands over a reply that was not streamed after all


async def stream_events(url: str, headers: dict, payload: dict, timeout: float = 300.0,
                        attempts: int = 4, private: bool = False) -> AsyncIterator[dict]:
    """POST a request that asks for a server-sent event stream and yield the JSON of each `data:` line.

    Until the reply starts it retries exactly as post_json does. Once events are flowing nothing is retried:
    text may already be in front of the operator, so a broken stream is an error the caller reports.
    A server that ignores the request for a stream and answers with one JSON document yields {WHOLE: document}.
    """
    last, status = "", None
    async with net.client(private, timeout=httpx.Timeout(timeout, connect=15.0)) as client:
        for attempt in range(attempts):
            started = False
            try:
                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code >= 300:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        last, status = f"HTTP {resp.status_code} from {url}: {body[:600]}", resp.status_code
                        if resp.status_code not in RETRYABLE:
                            raise LLMError(last, status)
                        retry_after = resp.headers.get("retry-after", "")
                        if retry_after.replace(".", "", 1).isdigit():
                            await asyncio.sleep(min(float(retry_after), 30.0))
                            continue
                    elif "text/event-stream" not in resp.headers.get("content-type", ""):
                        started = True
                        try:
                            yield {WHOLE: json.loads(await resp.aread())}
                        except ValueError as exc:
                            raise LLMError(f"{url} returned a non-JSON response") from exc
                        return
                    else:
                        async for line in resp.aiter_lines():
                            if not line.startswith("data:"):
                                continue                    # event names, comments and keep-alives
                            data = line[5:].strip()
                            if not data or data == "[DONE]":
                                continue
                            try:
                                event = json.loads(data)
                            except ValueError:
                                continue
                            if isinstance(event, dict):
                                started = True
                                yield event
                        return
            except httpx.HTTPError as exc:
                if started:
                    raise LLMError(f"the reply from {url} stopped arriving: {exc.__class__.__name__}: {exc}") from exc
                last, status = f"cannot reach {url}: {exc.__class__.__name__}: {exc}", None
            if attempt < attempts - 1:
                await asyncio.sleep(min(2.0 ** attempt, 20.0))
    raise LLMError(last, status)
