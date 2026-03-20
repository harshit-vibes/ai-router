"""
PriceOS AI Router Demonstration
================================

Demonstrates PriceOS's multi-provider AI architecture with manual routing
between three providers:

  1. OpenRouter  — Aggregator (Claude, GPT, Llama, etc. via one API)
  2. Google Gemini — Direct Google AI API
  3. Lyzr         — Pre-deployed specialized agents in Lyzr Studio

This mirrors the production setup in:
  - agents/backend.py            (Python backend abstraction)
  - agents/backends/             (OpenRouter + Lyzr implementations)
  - src/lib/ai/gateway.ts        (TypeScript gateway with factory pattern)

Usage:
  # Set at least one provider key:
  export OPENROUTER_API_KEY=sk-or-...
  export GEMINI_API_KEY=AIza...
  export LYZR_API_KEY=sk-...

  python ai_router_demonstration.py
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

# ---------------------------------------------------------------------------
# Provider enum — the three backends PriceOS can route to
# ---------------------------------------------------------------------------

class Provider(str, Enum):
    OPENROUTER = "openrouter"
    GEMINI = "gemini"
    LYZR = "lyzr"


# ---------------------------------------------------------------------------
# Abstract backend (same pattern as agents/backend.py)
# ---------------------------------------------------------------------------

class AIBackend(ABC):
    """Unified interface every provider implements."""

    name: str

    @abstractmethod
    async def complete(
        self,
        prompt: str,
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
        response_format: str = "text",  # "text" | "json"
    ) -> str:
        """Send a prompt and return the completion text."""
        ...

    @abstractmethod
    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> str:
        """Multi-turn chat completion."""
        ...


# ---------------------------------------------------------------------------
# 1. OpenRouter backend (mirrors agents/backends/pydantic_backend.py)
# ---------------------------------------------------------------------------

class OpenRouterBackend(AIBackend):
    """
    Routes through OpenRouter's unified API.
    Supports 200+ models from Anthropic, OpenAI, Meta, Mistral, etc.

    Production usage: agents/backends/pydantic_backend.py
    """

    name = "OpenRouter"
    API_URL = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, api_key: str, default_model: str = "anthropic/claude-sonnet-4"):
        self.api_key = api_key
        self.default_model = default_model

    async def complete(
        self,
        prompt: str,
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
        response_format: str = "text",
    ) -> str:
        return await self.chat(
            [{"role": "user", "content": prompt}],
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> str:
        import httpx

        body = {
            "model": model or self.default_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                self.API_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "HTTP-Referer": "https://priceos.app",
                    "X-Title": "PriceOS",
                    "Content-Type": "application/json",
                },
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]


# ---------------------------------------------------------------------------
# 2. Google Gemini backend (direct API)
# ---------------------------------------------------------------------------

class GeminiBackend(AIBackend):
    """
    Direct Google Generative AI API.
    Uses the REST endpoint — no SDK dependency required.
    """

    name = "Gemini"
    API_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: str, default_model: str = "gemini-2.0-flash"):
        self.api_key = api_key
        self.default_model = default_model

    async def complete(
        self,
        prompt: str,
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
        response_format: str = "text",
    ) -> str:
        import httpx

        model_id = model or self.default_model
        url = f"{self.API_URL}/{model_id}:generateContent?key={self.api_key}"

        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }

        if response_format == "json":
            body["generationConfig"]["responseMimeType"] = "application/json"

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> str:
        import httpx

        model_id = model or self.default_model
        url = f"{self.API_URL}/{model_id}:generateContent?key={self.api_key}"

        # Convert OpenAI-style messages to Gemini format
        contents = []
        for msg in messages:
            role = "model" if msg["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": msg["content"]}]})

        body = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, json=body)
            resp.raise_for_status()
            data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]


# ---------------------------------------------------------------------------
# 3. Lyzr backend (mirrors agents/backends/lyzr_backend.py)
# ---------------------------------------------------------------------------

class LyzrBackend(AIBackend):
    """
    Lyzr Studio pre-deployed agents.
    Each agent is specialized (competitor_scanner, event_detector, etc.).
    Falls back to generic agent if no custom agent is registered.

    Production usage: agents/backends/lyzr_backend.py
    """

    name = "Lyzr"
    API_URL = "https://agent-prod.studio.lyzr.ai"
    GENERIC_AGENT_ID = "69b1758e6e714dcb9ffe0975"

    def __init__(self, api_key: str, agent_id: str | None = None):
        self.api_key = api_key
        self.agent_id = agent_id or self.GENERIC_AGENT_ID

    async def complete(
        self,
        prompt: str,
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
        response_format: str = "text",
    ) -> str:
        return await self.chat(
            [{"role": "user", "content": prompt}],
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> str:
        import httpx

        url = f"{self.API_URL}/v3/inference/{self.agent_id}/chat/completions"

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                url,
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": self.api_key,
                },
                json={"messages": messages},
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]


# ---------------------------------------------------------------------------
# AI Router — manual provider switching
# ---------------------------------------------------------------------------

@dataclass
class AIRouter:
    """
    Routes AI requests to one of three providers.
    Switch at any time with `router.switch(Provider.GEMINI)`.

    This is the pattern used in production:
      - TypeScript: src/lib/ai/gateway.ts → createAIGateway(settings)
      - Python:     agents/backend.py      → get_backend()

    Both read from org-level config to decide which backend to use.
    This demo adds Gemini as a third option and allows runtime switching.
    """

    backends: dict[Provider, AIBackend] = field(default_factory=dict)
    active: Provider = Provider.OPENROUTER

    def register(self, provider: Provider, backend: AIBackend) -> None:
        """Register a backend for a provider."""
        self.backends[provider] = backend
        print(f"  Registered: {provider.value} -> {backend.name}")

    def switch(self, provider: Provider) -> None:
        """Switch the active provider."""
        if provider not in self.backends:
            raise ValueError(
                f"Provider '{provider.value}' not registered. "
                f"Available: {[p.value for p in self.backends]}"
            )
        old = self.active
        self.active = provider
        print(f"  Switched: {old.value} -> {provider.value}")

    @property
    def current(self) -> AIBackend:
        """Get the active backend."""
        return self.backends[self.active]

    @property
    def available_providers(self) -> list[str]:
        """List registered provider names."""
        return [p.value for p in self.backends]

    async def complete(self, prompt: str, **kwargs: Any) -> str:
        """Route completion to the active provider."""
        return await self.current.complete(prompt, **kwargs)

    async def chat(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        """Route chat to the active provider."""
        return await self.current.chat(messages, **kwargs)


# ---------------------------------------------------------------------------
# Factory — build router from environment variables
# ---------------------------------------------------------------------------

def create_router() -> AIRouter:
    """
    Build an AIRouter from environment variables.
    Mirrors the factory pattern in:
      - agents/backend.py    → get_backend()
      - src/lib/ai/gateway.ts → createAIGateway(settings)
    """
    router = AIRouter()

    # OpenRouter
    if key := os.environ.get("OPENROUTER_API_KEY"):
        router.register(
            Provider.OPENROUTER,
            OpenRouterBackend(api_key=key),
        )

    # Gemini
    if key := os.environ.get("GEMINI_API_KEY"):
        router.register(
            Provider.GEMINI,
            GeminiBackend(api_key=key),
        )

    # Lyzr
    if key := os.environ.get("LYZR_API_KEY"):
        router.register(
            Provider.LYZR,
            LyzrBackend(api_key=key),
        )

    if not router.backends:
        raise EnvironmentError(
            "No AI provider keys found. Set at least one of:\n"
            "  OPENROUTER_API_KEY, GEMINI_API_KEY, LYZR_API_KEY"
        )

    # Default to whichever is available, in order of preference
    for provider in [Provider.OPENROUTER, Provider.GEMINI, Provider.LYZR]:
        if provider in router.backends:
            router.active = provider
            break

    return router


# ---------------------------------------------------------------------------
# Demo scenarios
# ---------------------------------------------------------------------------

DIVIDER = "-" * 60


async def demo_single_completion(router: AIRouter) -> None:
    """Example 1: Simple completion with the active provider."""
    print(f"\n{DIVIDER}")
    print("EXAMPLE 1: Single completion")
    print(f"Active provider: {router.active.value}")
    print(DIVIDER)

    prompt = (
        "You are a Dubai short-term rental pricing expert. "
        "Give a one-sentence pricing recommendation for a 2BR apartment "
        "in Dubai Marina during the F1 weekend. Be concise."
    )
    print(f"Prompt: {prompt[:80]}...")

    start = time.time()
    result = await router.complete(prompt)
    elapsed = time.time() - start

    print(f"\nResponse ({elapsed:.1f}s):\n{result}")


async def demo_provider_switching(router: AIRouter) -> None:
    """Example 2: Same prompt, different providers."""
    print(f"\n{DIVIDER}")
    print("EXAMPLE 2: Provider switching — same prompt, different backends")
    print(DIVIDER)

    prompt = "What are the top 3 factors affecting short-term rental pricing in Dubai? Answer in exactly 3 bullet points."

    for provider in router.backends:
        router.switch(provider)
        print(f"\n  [{provider.value.upper()}]")

        start = time.time()
        result = await router.complete(prompt, max_tokens=256)
        elapsed = time.time() - start

        # Show first 200 chars
        preview = result[:200] + ("..." if len(result) > 200 else "")
        print(f"  Response ({elapsed:.1f}s): {preview}")


async def demo_chat_conversation(router: AIRouter) -> None:
    """Example 3: Multi-turn chat conversation."""
    print(f"\n{DIVIDER}")
    print("EXAMPLE 3: Multi-turn chat")
    print(f"Active provider: {router.active.value}")
    print(DIVIDER)

    messages = [
        {
            "role": "user",
            "content": "I manage 5 properties in Dubai Marina. What data should I track for dynamic pricing?",
        },
    ]

    print(f"  User: {messages[0]['content']}")

    result = await router.chat(messages, max_tokens=256)
    print(f"  Assistant: {result[:200]}...")

    # Continue the conversation
    messages.append({"role": "assistant", "content": result})
    messages.append({
        "role": "user",
        "content": "Which of those is most important during Ramadan?",
    })

    print(f"\n  User: {messages[-1]['content']}")

    result = await router.chat(messages, max_tokens=256)
    print(f"  Assistant: {result[:200]}...")


async def demo_model_override(router: AIRouter) -> None:
    """Example 4: Override the model on a per-request basis."""
    print(f"\n{DIVIDER}")
    print("EXAMPLE 4: Per-request model override")
    print(DIVIDER)

    prompt = "Name one famous hotel in Dubai. One sentence only."

    # These model names work with the respective providers
    model_overrides: dict[Provider, str] = {
        Provider.OPENROUTER: "meta-llama/llama-4-maverick",
        Provider.GEMINI: "gemini-2.0-flash",
        Provider.LYZR: None,  # Lyzr uses pre-deployed agents, model is fixed
    }

    provider = router.active
    model = model_overrides.get(provider)
    if model:
        print(f"  Provider: {provider.value}, Model override: {model}")
        result = await router.complete(prompt, model=model, max_tokens=64)
        print(f"  Response: {result}")
    else:
        print(f"  Provider: {provider.value} (uses pre-deployed agent, no model override)")
        result = await router.complete(prompt, max_tokens=64)
        print(f"  Response: {result}")


async def demo_structured_output(router: AIRouter) -> None:
    """Example 5: JSON structured output (production pattern from PydanticAIBackend)."""
    print(f"\n{DIVIDER}")
    print("EXAMPLE 5: Structured JSON output")
    print(f"Active provider: {router.active.value}")
    print(DIVIDER)

    prompt = (
        "Analyze this Dubai rental listing and return JSON:\n"
        '{"property": "2BR Marina View", "peak_price_aed": <number>, '
        '"off_peak_price_aed": <number>, "occupancy_target_pct": <number>, '
        '"top_demand_driver": "<string>"}\n\n'
        "Property: 2-bedroom apartment in Dubai Marina, sea view, sleeps 4, "
        "recently renovated, close to JBR beach. Return ONLY the JSON."
    )

    result = await router.complete(prompt, response_format="json", max_tokens=256)
    print(f"  Raw response:\n  {result}")

    # Parse and pretty-print
    fence_re = re.compile(r"```(?:json)?\s*\n?(.*?)\n?\s*```", re.DOTALL)
    cleaned = result
    m = fence_re.search(result)
    if m:
        cleaned = m.group(1).strip()

    try:
        parsed = json.loads(cleaned)
        print(f"\n  Parsed JSON:\n  {json.dumps(parsed, indent=2)}")
    except json.JSONDecodeError:
        print(f"\n  (Could not parse as JSON — provider returned free-text)")


# ---------------------------------------------------------------------------
# Dry-run mode (no API keys needed)
# ---------------------------------------------------------------------------

class MockBackend(AIBackend):
    """Simulates a provider for dry-run demos when no API keys are set."""

    def __init__(self, name: str):
        self.name = name

    async def complete(self, prompt: str, **kwargs: Any) -> str:
        await asyncio.sleep(0.1)  # Simulate latency
        return f"[{self.name} mock response] Received {len(prompt)} chars. This is a simulated response for demonstration purposes."

    async def chat(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        await asyncio.sleep(0.1)
        return f"[{self.name} mock response] Chat with {len(messages)} messages. Simulated multi-turn response."


def create_mock_router() -> AIRouter:
    """Build a router with mock backends for dry-run demonstration."""
    router = AIRouter()
    router.register(Provider.OPENROUTER, MockBackend("OpenRouter"))
    router.register(Provider.GEMINI, MockBackend("Gemini"))
    router.register(Provider.LYZR, MockBackend("Lyzr"))
    router.active = Provider.OPENROUTER
    return router


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main() -> None:
    print("=" * 60)
    print("PriceOS AI Router Demonstration")
    print("=" * 60)
    print()
    print("Architecture (production):")
    print("  TypeScript: src/lib/ai/gateway.ts   -> createAIGateway()")
    print("  Python:     agents/backend.py        -> get_backend()")
    print("  This demo:  AIRouter with 3 providers")
    print()

    # Check for API keys
    has_keys = any(
        os.environ.get(k)
        for k in ["OPENROUTER_API_KEY", "GEMINI_API_KEY", "LYZR_API_KEY"]
    )

    if has_keys:
        print("API keys detected — running LIVE demos\n")
        router = create_router()
    else:
        print("No API keys found — running in DRY-RUN mode (mock responses)")
        print("Set OPENROUTER_API_KEY, GEMINI_API_KEY, or LYZR_API_KEY for live calls\n")
        router = create_mock_router()

    print(f"Registered providers: {router.available_providers}")
    print(f"Active provider:      {router.active.value}")

    # --- Run examples ---

    await demo_single_completion(router)
    await demo_provider_switching(router)

    # Reset to first available provider for remaining demos
    router.switch(list(router.backends.keys())[0])

    await demo_chat_conversation(router)
    await demo_model_override(router)
    await demo_structured_output(router)

    # --- Summary ---
    print(f"\n{'=' * 60}")
    print("Summary")
    print("=" * 60)
    print(f"""
How the router works in PriceOS:

  1. Org settings store the active provider + API keys
     (organizations.settings JSONB → aiGateway field)

  2. Factory reads config and returns the right backend:
     - TypeScript: createAIGateway(settings)  → OpenRouterGateway | LyzrGateway
     - Python:     get_backend()              → PydanticAIBackend | LyzrBackend

  3. All callers use the unified interface — they don't know
     which provider is behind the call.

  4. Switching providers is a one-line config change:
     router.switch(Provider.GEMINI)  # That's it.

Provider comparison:
  ┌──────────────┬────────────────────────────────┬─────────────┐
  │ Provider     │ Best for                       │ Models      │
  ├──────────────┼────────────────────────────────┼─────────────┤
  │ OpenRouter   │ Model variety, fallback chains  │ 200+        │
  │ Gemini       │ Cost-effective, fast inference  │ Gemini 2.x  │
  │ Lyzr         │ Pre-built specialized agents   │ Agent-based │
  └──────────────┴────────────────────────────────┴─────────────┘
""")


if __name__ == "__main__":
    asyncio.run(main())
