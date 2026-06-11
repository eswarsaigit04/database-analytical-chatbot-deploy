"""
utils/llm_auth.py
=================
Resolves the correct API key and base URL for LLM calls.

Priority:
  1. AGENT_LLM_API_KEY  — explicit override (set this to use any non-OpenRouter provider)
  2. URL-based heuristic — openrouter.ai URL → OPENROUTER_API_KEY, else → API_KEY
  3. Final fallback      — OPENROUTER_API_KEY

Usage:
    from utils.llm_auth import resolve_api_key
    key = resolve_api_key(INVOKE_URL)
"""

import os


def resolve_api_key(invoke_url: str = "") -> str:
    override = os.getenv("AGENT_LLM_API_KEY", "").strip()
    if override:
        return override
    url = (invoke_url or "").lower()
    if "openrouter.ai" in url:
        return os.getenv("OPENROUTER_API_KEY", "")
    if "groq.com" in url:
        return os.getenv("GROQ_API_KEY", "")
    if "googleapis.com" in url:
        return os.getenv("GEMINI_API_KEY", "")
    if "nvidia.com" in url:
        return os.getenv("NVIDIA_API_KEY", "")
    if "anthropic.com" in url:
        return os.getenv("ANTHROPIC_API_KEY", "")
    return os.getenv("API_KEY") or os.getenv("OPENROUTER_API_KEY", "")

