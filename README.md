# AI Router Demonstration

A Python demonstration of a **multi-provider AI router** that switches between three LLM backends with a single line of code.

Built as a reference implementation extracted from [PriceOS](https://github.com/harshit-vibes/priceos-v2) — an AI-powered revenue management system for Dubai short-term rentals.

---

## Providers

| Provider | What it is | API Style | Models |
|----------|-----------|-----------|--------|
| **OpenRouter** | Aggregator — one API key, 200+ models | OpenAI-compatible | Claude, GPT, Llama, Mistral, etc. |
| **Google Gemini** | Direct Google AI | REST (generateContent) | Gemini 2.0 Flash, Pro, etc. |
| **Lyzr** | Pre-deployed specialized agents | Agent inference API | Agent-based (model baked into agent) |

---

## Architecture

```
                         ┌─────────────────┐
                         │    AIRouter      │
                         │  .switch(provider)│
                         └────────┬─────────┘
                                  │
                ┌─────────────────┼─────────────────┐
                │                 │                 │
        ┌───────▼──────┐  ┌──────▼───────┐  ┌──────▼──────┐
        │ OpenRouter   │  │   Gemini     │  │    Lyzr     │
        │ Backend      │  │   Backend    │  │   Backend   │
        └───────┬──────┘  └──────┬───────┘  └──────┬──────┘
                │                │                 │
                ▼                ▼                 ▼
        openrouter.ai    googleapis.com    studio.lyzr.ai
        (200+ models)    (Gemini family)   (Custom agents)
```

**Key design patterns:**

- **Abstract base class** (`AIBackend`) — every provider implements `complete()` and `chat()`
- **Factory function** (`create_router()`) — reads environment variables, registers available providers
- **Runtime switching** (`router.switch()`) — change provider mid-execution, no restart needed
- **Dry-run mode** — runs with mock responses when no API keys are set

This mirrors the production code:
- **Python layer**: `agents/backend.py` → `AgentBackend` ABC + `get_backend()` factory
- **TypeScript layer**: `src/lib/ai/gateway.ts` → `AIGateway` interface + `createAIGateway()` factory

---

## Quick Start

### 1. Clone

```bash
git clone https://github.com/harshit-vibes/ai-router.git
cd ai-router
```

### 2. Install dependency

```bash
pip install httpx
```

> `httpx` is the only external dependency. Everything else is Python stdlib.

### 3. Run in dry-run mode (no keys needed)

```bash
python ai_router_demonstration.py
```

This runs all 5 examples with mock responses so you can see the routing flow.

### 4. Run with real API keys

```bash
# Set one or more provider keys
export OPENROUTER_API_KEY=sk-or-v1-...
export GEMINI_API_KEY=AIza...
export LYZR_API_KEY=sk-...

python ai_router_demonstration.py
```

The router auto-detects which keys are present and registers only those providers.

---

## What the Demo Covers

### Example 1 — Single Completion

Simple prompt-in, text-out with the active provider.

```python
result = await router.complete("Give a pricing recommendation for a 2BR in Dubai Marina during F1.")
```

### Example 2 — Provider Switching

The same prompt is sent to every registered provider. Shows how responses differ across backends.

```python
for provider in router.backends:
    router.switch(provider)
    result = await router.complete(prompt)
```

### Example 3 — Multi-Turn Chat

A two-turn conversation that maintains context (message history passed to the provider).

```python
messages = [{"role": "user", "content": "What data should I track for dynamic pricing?"}]
reply = await router.chat(messages)

messages.append({"role": "assistant", "content": reply})
messages.append({"role": "user", "content": "Which is most important during Ramadan?"})
reply = await router.chat(messages)
```

### Example 4 — Per-Request Model Override

Override the default model on a single call without changing the router config.

```python
# Use Llama 4 via OpenRouter instead of the default Claude
result = await router.complete(prompt, model="meta-llama/llama-4-maverick")
```

### Example 5 — Structured JSON Output

Request JSON-formatted responses and parse them. Includes fence-stripping logic (handles ```json blocks).

```python
result = await router.complete(prompt, response_format="json")
parsed = json.loads(result)  # {"property": "2BR Marina View", "peak_price_aed": 850, ...}
```

---

## Code Walkthrough

### File: `ai_router_demonstration.py`

| Section | Lines | What it does |
|---------|-------|-------------|
| `Provider` enum | ~42-45 | Defines the three provider identifiers |
| `AIBackend` ABC | ~52-80 | Abstract base with `complete()` and `chat()` methods |
| `OpenRouterBackend` | ~87-148 | Calls `openrouter.ai/api/v1/chat/completions` (OpenAI-compatible) |
| `GeminiBackend` | ~155-230 | Calls Google `generativelanguage.googleapis.com` REST API, converts message format |
| `LyzrBackend` | ~237-293 | Calls Lyzr Studio agent inference endpoint with agent ID routing |
| `AIRouter` | ~300-349 | Dataclass that holds backends, switches active provider, proxies calls |
| `create_router()` | ~356-398 | Factory that reads env vars and builds the router |
| `demo_*` functions | ~408-539 | Five runnable examples |
| `MockBackend` | ~546-558 | Simulates a provider for dry-run mode |
| `main()` | ~575-647 | Entry point — detects keys, runs all demos, prints summary |

### How each provider API differs

**OpenRouter** — OpenAI-compatible format:
```python
POST https://openrouter.ai/api/v1/chat/completions
Headers: Authorization: Bearer sk-or-...
Body: {"model": "anthropic/claude-sonnet-4", "messages": [...]}
```

**Gemini** — Google's native format:
```python
POST https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key=AIza...
Body: {"contents": [{"parts": [{"text": "..."}]}], "generationConfig": {...}}
```

**Lyzr** — Agent-scoped inference:
```python
POST https://agent-prod.studio.lyzr.ai/v3/inference/{agent_id}/chat/completions
Headers: x-api-key: sk-...
Body: {"messages": [...]}
```

The `AIBackend` ABC abstracts these differences — callers never see the provider-specific format.

---

## Testing Guide

### Test 1: Dry Run (no API keys)

```bash
# Unset all keys to force mock mode
unset OPENROUTER_API_KEY GEMINI_API_KEY LYZR_API_KEY

python ai_router_demonstration.py
```

**Expected:** All 5 examples run with `[MockBackend mock response]` outputs. Verifies the routing logic works.

### Test 2: Single Provider

```bash
export OPENROUTER_API_KEY=sk-or-v1-...
python ai_router_demonstration.py
```

**Expected:** Examples 1, 3, 4, 5 use OpenRouter. Example 2 only runs OpenRouter (no other providers registered).

### Test 3: Multiple Providers

```bash
export OPENROUTER_API_KEY=sk-or-v1-...
export LYZR_API_KEY=sk-...
python ai_router_demonstration.py
```

**Expected:** Example 2 shows side-by-side responses from both providers. Switching happens automatically.

### Test 4: All Three Providers

```bash
export OPENROUTER_API_KEY=sk-or-v1-...
export GEMINI_API_KEY=AIza...
export LYZR_API_KEY=sk-...
python ai_router_demonstration.py
```

**Expected:** Full demo — all three providers respond in Example 2, provider comparison visible.

### Test 5: Use It as a Library

```python
import asyncio
from ai_router_demonstration import AIRouter, Provider, OpenRouterBackend

router = AIRouter()
router.register(Provider.OPENROUTER, OpenRouterBackend(api_key="sk-or-..."))
router.active = Provider.OPENROUTER

async def main():
    # Normal text output
    text = await router.complete("What is Dubai Marina known for?")
    print(text)

    # Structured JSON output
    data = await router.complete(
        'Return JSON: {"landmark": "<name>", "year_built": <number>}',
        response_format="json",
    )
    print(data)

asyncio.run(main())
```

### Test 6: Verify Provider Switching Mid-Conversation

```python
import asyncio
from ai_router_demonstration import create_router, Provider

async def main():
    router = create_router()

    # Start with OpenRouter
    router.switch(Provider.OPENROUTER)
    r1 = await router.complete("Say 'hello from OpenRouter'")

    # Switch to Lyzr mid-session
    router.switch(Provider.LYZR)
    r2 = await router.complete("Say 'hello from Lyzr'")

    print(r1)
    print(r2)

asyncio.run(main())
```

---

## Getting API Keys

| Provider | Where to get a key | Free tier |
|----------|--------------------|-----------|
| **OpenRouter** | [openrouter.ai/keys](https://openrouter.ai/keys) | $1 free credit on signup |
| **Google Gemini** | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | Generous free tier |
| **Lyzr** | [studio.lyzr.ai](https://studio.lyzr.ai) | Free tier available |

---

## Sample Output (Live Run)

```
============================================================
PriceOS AI Router Demonstration
============================================================

API keys detected — running LIVE demos

  Registered: openrouter -> OpenRouter
  Registered: lyzr -> Lyzr
Registered providers: ['openrouter', 'lyzr']
Active provider:      openrouter

------------------------------------------------------------
EXAMPLE 1: Single completion
Active provider: openrouter
------------------------------------------------------------
Response (3.6s):
Increase your 2BR Dubai Marina apartment rate by 300-400% above normal pricing
(typically AED 2,000-3,000/night) during F1 weekend due to extremely high demand.

------------------------------------------------------------
EXAMPLE 5: Structured JSON output
Active provider: openrouter
------------------------------------------------------------
  Parsed JSON:
  {
    "property": "2BR Marina View",
    "peak_price_aed": 850,
    "off_peak_price_aed": 550,
    "occupancy_target_pct": 75,
    "top_demand_driver": "sea view and JBR beach proximity"
  }
```

---

## FAQ

### Do I need all three API keys to run this?

**No.** You need at least one. The router auto-detects which keys are set and registers only those providers. If you only have an OpenRouter key, it runs with OpenRouter alone. The provider-switching demo (Example 2) will simply iterate over whichever providers are available.

### Do I need to set up separate agents for Lyzr?

**It depends on your use case.** For this demo, no — it uses the Lyzr **generic agent** (`69b1758e6e714dcb9ffe0975`) that comes with every Lyzr account. In PriceOS production, we deploy **four specialized agents** (competitor_scanner, event_detector, seasonality_analyzer, insight_agent) via `agents/deploy.py`. Each agent has a tailored system prompt and is optimized for its task. You can pass a custom `agent_id` when creating the backend:

```python
LyzrBackend(api_key="sk-...", agent_id="your_custom_agent_id")
```

### How is this different from just calling APIs directly?

The router gives you a **unified interface** across all three providers. Your application code calls `router.complete(prompt)` and doesn't know or care whether it's hitting OpenRouter, Gemini, or Lyzr. This lets you:

- Switch providers without changing any calling code
- A/B test responses across providers
- Fall back to another provider if one is down
- Compare cost/quality/speed side by side

### Can I use OpenRouter to access Gemini models?

**Yes.** OpenRouter supports Gemini models (e.g., `google/gemini-2.0-flash`). The separate `GeminiBackend` exists for when you want to hit Google's API directly — for example, to use Gemini-specific features like native JSON mode (`responseMimeType`) or to avoid the OpenRouter middleman for latency-sensitive calls.

### Why three providers instead of just one?

Each provider has different strengths:

| Scenario | Best provider | Why |
|----------|--------------|-----|
| Need model variety (Claude, GPT, Llama) | **OpenRouter** | 200+ models, one API key |
| Cost-sensitive, high-volume inference | **Gemini** | Generous free tier, fast |
| Specialized domain agents with baked-in prompts | **Lyzr** | Agent Studio, no prompt management |
| Want to A/B test across models | **OpenRouter** | Switch models in one param |
| Compliance requires a specific provider | **Gemini / direct** | No aggregator in the middle |

### Does Lyzr support model overrides like OpenRouter?

**No.** Lyzr agents have the model baked in at deployment time (configured in Lyzr Studio). When you call a Lyzr agent, it uses whatever model was set during agent creation. To change the model, you redeploy the agent. This is by design — Lyzr agents are tuned as a unit (system prompt + model + parameters).

### Can I add a fourth provider?

Yes. Implement the `AIBackend` abstract class with `complete()` and `chat()` methods, then register it:

```python
class MyCustomBackend(AIBackend):
    name = "MyProvider"

    async def complete(self, prompt, **kwargs):
        # Your API call here
        ...

    async def chat(self, messages, **kwargs):
        # Your API call here
        ...

router.register(Provider("my_provider"), MyCustomBackend())
```

### What's the `response_format="json"` parameter?

It tells the provider you want structured JSON back. How it works differs per provider:

- **OpenRouter**: Sends `"response_format": {"type": "json_object"}` (OpenAI-compatible)
- **Gemini**: Sets `"responseMimeType": "application/json"` in `generationConfig`
- **Lyzr**: Not directly supported — JSON output depends on the agent's system prompt

The demo includes fence-stripping logic (removes ` ```json ` wrappers) since some models wrap JSON in markdown code blocks.

### Is this async-only?

Yes, all backends use `httpx.AsyncClient` and Python's `asyncio`. This matches PriceOS production where agents run as async FastAPI endpoints. If you need sync usage:

```python
import asyncio
result = asyncio.run(router.complete("your prompt"))
```

### How does PriceOS decide which provider to use in production?

The provider is configured **per organization** in the database:

```
organizations.settings (JSONB) → {
  "aiGateway": "openrouter" | "lyzr",
  "openrouterApiKey": "sk-or-...",
  "lyzrApiKey": "sk-...",
  "defaultModel": "anthropic/claude-sonnet-4"
}
```

The factory function reads this config and returns the right backend. Property managers can switch providers from the Settings page without any code changes.

### What happens if a provider API call fails?

In this demo, errors propagate as `httpx.HTTPStatusError` exceptions. In PriceOS production, the backends have:

- **Retry with repair prompts** — if JSON validation fails, the response is sent back to the model with the error message and schema, asking it to fix the output (see `pydantic_backend.py` lines 46-57)
- **Structured output fallback** — if a model doesn't support `json_schema` format, it falls back to `json_object` (see `pydantic_backend.py` lines 37-40)
- **Timeout handling** — 60s for OpenRouter/Gemini, 120s for Lyzr (agent inference is slower)

### What Python version do I need?

**Python 3.10+** — the code uses `match` statements (`X | Y` union types) and walrus operators (`:=`).

---

## License

MIT
