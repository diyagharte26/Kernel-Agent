"""Bring-your-own LLM: providers are rows in the database, added by the operator at runtime."""
from __future__ import annotations

from ..crypto import SecretBox
from .anthropic import AnthropicClient
from .base import FAILOVER, LLMClient, LLMError, LLMResponse, ToolCall, ToolSpec
from .chain import ChainClient, Link
from .openai_compat import OpenAICompatClient

KINDS = {
    "openai": "OpenAI-compatible (OpenAI, OpenRouter, Ollama, vLLM, LiteLLM, SUSE AI, Mistral, ...)",
    "anthropic": "Anthropic Messages API",
}


def build_client(provider: dict, box: SecretBox, private: bool = False) -> LLMClient:
    key = box.decrypt(provider.get("api_key_enc") or "")
    args = (provider["base_url"], provider["model"], key, provider.get("max_tokens"), provider.get("temperature"), private)
    if provider["kind"] == "anthropic":
        return AnthropicClient(*args)
    if provider["kind"] == "openai":
        return OpenAICompatClient(*args)
    raise LLMError(f"Unknown provider kind: {provider['kind']}")


__all__ = ["ChainClient", "FAILOVER", "KINDS", "Link", "LLMClient", "LLMError", "LLMResponse", "ToolCall", "ToolSpec", "build_client"]
