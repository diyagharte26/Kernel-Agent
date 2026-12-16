"""Several providers as one: the next takes over when the one before it cannot answer."""
from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import AsyncIterator, Callable

from .base import FAILOVER, LLMClient, LLMError, LLMResponse, ToolSpec


@dataclass
class Link:
    name: str
    build: Callable[[], LLMClient]
    context_tokens: int | None = None


class ChainClient:
    """Asks the first provider; on a failure another one could make good (no credit, a limit, an outage, a refused
    key), asks the next and stays with it for the rest of the turn. A reply whose text is already on the
    operator's screen is never started again elsewhere."""

    def __init__(self, links: list[Link]):
        self._links, self._at = links, 0
        self._clients: dict[int, LLMClient] = {}
        self._notices: list[str] = []

    @property
    def context_tokens(self) -> int | None:
        return self._links[self._at].context_tokens

    def notices(self) -> list[str]:
        """What the operator should know about switches since the last time this was asked."""
        out, self._notices = self._notices, []
        return out

    def _client(self) -> LLMClient:
        if self._at not in self._clients:
            try:
                self._clients[self._at] = self._links[self._at].build()
            except ValueError as exc:                 # its stored key cannot be decrypted
                raise LLMError(str(exc), kind="auth") from exc
        return self._clients[self._at]

    def _advance(self, exc: LLMError) -> bool:
        if exc.kind not in FAILOVER or self._at + 1 >= len(self._links):
            return False
        failed, self._at = self._links[self._at], self._at + 1
        self._notices.append(f"{failed.name} did not answer ({str(exc)[:200]}). {self._links[self._at].name} answers instead.")
        return True

    async def complete(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> LLMResponse:
        while True:
            try:
                return await self._client().complete(system, messages, tools)
            except LLMError as exc:
                if not self._advance(exc):
                    raise

    async def stream(self, system: str, messages: list[dict], tools: list[ToolSpec]) -> AsyncIterator[str | LLMResponse]:
        while True:
            begun = False
            try:
                client = self._client()
                stream = getattr(client, "stream", None)
                if stream is None:
                    yield await client.complete(system, messages, tools)
                    return
                async with contextlib.aclosing(stream(system, messages, tools)) as parts:
                    async for part in parts:
                        begun = True
                        yield part
                return
            except LLMError as exc:
                if begun or not self._advance(exc):
                    raise

    async def list_models(self) -> list[str]:
        return await self._client().list_models()
