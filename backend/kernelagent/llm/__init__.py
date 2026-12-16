"""Bring-your-own LLM: providers are rows in the database, added by the operator at runtime."""
from __future__ import annotations

import re

from ..crypto import SecretBox
from .anthropic import AnthropicClient
from .base import FAILOVER, LLMClient, LLMError, LLMResponse, ToolCall, ToolSpec
from .chain import ChainClient, Link
from .openai_compat import OpenAICompatClient

KINDS = {
    "openai": "OpenAI-compatible (OpenAI, OpenRouter, Ollama, vLLM, LiteLLM, SUSE AI, Mistral, ...)",
    "anthropic": "Anthropic Messages API",
}


def make_client(kind: str, base_url: str, model: str, key: str = "", max_tokens: int | None = None,
                temperature: float | None = None, private: bool = False) -> LLMClient:
    args = (base_url, model, key, max_tokens, temperature, private)
    if kind == "anthropic":
        return AnthropicClient(*args)
    if kind == "openai":
        return OpenAICompatClient(*args)
    raise LLMError(f"Unknown provider kind: {kind}")


def build_client(provider: dict, box: SecretBox, private: bool = False) -> LLMClient:
    key = box.decrypt(provider.get("api_key_enc") or "")
    return make_client(provider["kind"], provider["base_url"], provider["model"], key,
                       provider.get("max_tokens"), provider.get("temperature"), private)


# Model ids an endpoint lists that cannot hold a chat with tools: embeddings, speech, images, moderation, old completions.
_NOT_CHAT = re.compile(r"embed|whisper|tts|transcribe|dall-e|gpt-image|moderation|davinci|babbage|realtime|"
                       r"audio|sora|rerank", re.IGNORECASE)


def chat_models(ids: list[str]) -> list[str]:
    """The ids worth offering in the model list: unique, in the endpoint's order, without the ones that cannot chat."""
    seen: dict[str, None] = {}
    for model in ids:
        if isinstance(model, str) and model.strip() and not _NOT_CHAT.search(model):
            seen.setdefault(model.strip(), None)
    return list(seen)[:500]


__all__ = ["ChainClient", "FAILOVER", "KINDS", "Link", "LLMClient", "LLMError", "LLMResponse", "ToolCall", "ToolSpec", "build_client", "chat_models",
           "make_client"]
