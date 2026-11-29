from typing import List, Dict, Any
import httpx
from .config import settings

TIER_MODELS = {
    "lite": settings.MODEL_LITE,
    "pro": settings.MODEL_PRO,
    "ultra": settings.MODEL_ULTRA,
}

async def search_web_searxng(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    if not query.strip():
        return []
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                settings.SEARXNG_URL,
                params={"q": query, "format": "json"},
            )
            resp.raise_for_status()
            data = resp.json()
            results = []
            for item in data.get("results", [])[:max_results]:
                results.append({
                    "title": item.get("title", ""),
                    "url": item.get("url", ""),
                    "snippet": item.get("content", ""),
                })
            return results
    except Exception as exc:
        return [{"title": "SearXNG Fallback", "url": "", "snippet": f"Search unavailable: {exc}"}]

async def generate_self_hosted_reply(
    prompt: str,
    tier: str = "pro",
    web_search: bool = True,
    deep_reasoning: bool = False,
) -> Dict[str, Any]:
    normalized_tier = tier.lower() if tier.lower() in TIER_MODELS else "pro"
    model_name = TIER_MODELS[normalized_tier]

    sources: List[Dict[str, str]] = []
    context_block = ""
    if web_search:
        sources = await search_web_searxng(prompt)
        if sources:
            formatted = "\n".join(
                f"- [{s['title']}]({s['url']}): {s['snippet']}" for s in sources
            )
            context_block = f"\n\nLive Web Search Results:\n{formatted}\n"

    system_prompt = (
        "You are RAHIM AI, a self-hosted AI assistant. "
        f"Current tier: {normalized_tier.upper()}. "
        "Provide clear, accurate, structured answers."
    )
    if deep_reasoning or normalized_tier == "ultra":
        system_prompt += " Reason step-by-step thoroughly before concluding."

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"{prompt}{context_block}"},
    ]

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                settings.OLLAMA_URL,
                json={"model": model_name, "messages": messages, "stream": False},
            )
            resp.raise_for_status()
            payload = resp.json()
            content = payload.get("message", {}).get("content", "")
            return {
                "model": model_name,
                "tier": normalized_tier,
                "reply": content,
                "sources": sources,
            }
    except Exception as exc:
        return {
            "model": model_name,
            "tier": normalized_tier,
            "reply": (
                f"[Self-Hosted Engine Ready | Tier: {normalized_tier.upper()} | Model: {model_name}]\n"
                f"Connect your local/GPU inference endpoint at {settings.OLLAMA_URL} to stream live model tokens.\n"
                f"Engine status: {exc}"
            ),
            "sources": sources,
        }
