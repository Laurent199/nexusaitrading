"""LLM client with provider fallback chain.

Order: OpenAI -> Gemini -> Groq -> DeepSeek. Each provider is tried in
turn; the first successful response wins. All calls are server-side only —
keys never reach the frontend.

Env vars: OPENAI_API_KEY/OPENAI_MODEL, GEMINI_API_KEY/GEMINI_MODEL,
GROQ_API_KEY/GROQ_MODEL, DEEPSEEK_API_KEY/DEEPSEEK_MODEL
"""

import os
from dataclasses import dataclass

import httpx

OPENAI_COMPAT = {
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", "OPENAI_MODEL", "gpt-4o-mini"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "GROQ_MODEL", "openai/gpt-oss-120b"),
    "deepseek": ("https://api.deepseek.com/v1", "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL", "deepseek-chat"),
}

FALLBACK_ORDER = ["openai", "gemini", "groq", "deepseek"]


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str


def _configured() -> list[str]:
    providers = []
    if os.environ.get("OPENAI_API_KEY"):
        providers.append("openai")
    if os.environ.get("GEMINI_API_KEY"):
        providers.append("gemini")
    if os.environ.get("GROQ_API_KEY"):
        providers.append("groq")
    if os.environ.get("DEEPSEEK_API_KEY"):
        providers.append("deepseek")
    return [p for p in FALLBACK_ORDER if p in providers]


async def _call_openai_compat(client: httpx.AsyncClient, provider: str, messages: list[dict]) -> LLMResponse:
    base, key_env, model_env, default_model = OPENAI_COMPAT[provider]
    model = os.environ.get(model_env, default_model)
    resp = await client.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {os.environ[key_env]}"},
        json={"model": model, "messages": messages, "temperature": 0.2},
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    return LLMResponse(
        text=data["choices"][0]["message"]["content"],
        provider=provider,
        model=model,
    )


async def _call_gemini(client: httpx.AsyncClient, messages: list[dict]) -> LLMResponse:
    key = os.environ["GEMINI_API_KEY"]
    model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
    # Gemini uses a different shape: system instruction + contents
    system = next((m["content"] for m in messages if m["role"] == "system"), "")
    contents = [
        {"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]}
        for m in messages
        if m["role"] != "system"
    ]
    body: dict = {"contents": contents}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    resp = await client.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        params={"key": key},
        json=body,
        timeout=60,
    )
    resp.raise_for_status()
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return LLMResponse(text=text, provider="gemini", model=model)


async def chat(messages: list[dict], max_tokens: int | None = None) -> LLMResponse:
    """Send a chat request, falling back through configured providers."""
    providers = _configured()
    if not providers:
        raise RuntimeError("No AI provider API keys configured")

    errors = []
    async with httpx.AsyncClient() as client:
        for provider in providers:
            try:
                if provider == "gemini":
                    return await _call_gemini(client, messages)
                return await _call_openai_compat(client, provider, messages)
            except Exception as e:
                errors.append(f"{provider}: {e}")
                continue
    raise RuntimeError("All AI providers failed: " + " | ".join(errors))
