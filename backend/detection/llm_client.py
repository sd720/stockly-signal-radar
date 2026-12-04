from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Optional

import httpx
import tiktoken

from backend.models import SignalDefinition

SYSTEM_PROMPT_TEMPLATE = """You are Signal Radar, a GTM analyst for manufacturing.
You look for business pain, not technology buzzwords.
You never report a signal without a word-for-word quote from the source.
You say whether each signal is stated (direct) or inferred (indirect).
You favor precision over recall, because a false Hot lead wastes a rep's time.
You weigh signals by strength and recency.
You always return structured output."""

# Pricing per 1M tokens (USD) for transparent cost observability
MODEL_PRICING = {
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4.1-mini": {"input": 0.40, "output": 1.60},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "ollama": {"input": 0.0, "output": 0.0},
    "local_semantic": {"input": 0.0, "output": 0.0},
}


@dataclass
class LLMUsage:
    provider: str = "local_semantic"
    model: str = "local_semantic_v1"
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0


def count_tokens(text: str) -> int:
    try:
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        return max(1, len(text) // 4)


def estimate_cost(model: str, in_tok: int, out_tok: int) -> float:
    rates = MODEL_PRICING.get(model, {"input": 0.15, "output": 0.60})
    return round((in_tok * rates["input"] + out_tok * rates["output"]) / 1_000_000.0, 6)


class SignalLLMClient:
    """Optional LLM classifier for indirect buying signals with strict token/cost tracking."""

    def __init__(self) -> None:
        self.openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
        self.gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
        self.ollama_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip()
        self.ollama_model = os.getenv("OLLAMA_MODEL", "").strip()

    @property
    def active_provider(self) -> str:
        if self.openai_key:
            return f"openai:{self.openai_model}"
        if self.gemini_key:
            return f"gemini:{self.gemini_model}"
        if self.ollama_model:
            return f"ollama:{self.ollama_model}"
        return "local_semantic"

    @property
    def is_llm_available(self) -> bool:
        return bool(self.openai_key or self.gemini_key or self.ollama_model)

    def build_user_prompt(
        self,
        company: str,
        source_type: str,
        excerpt: str,
        signals: list[SignalDefinition],
    ) -> str:
        catalog = "\n".join(
            f"- {s.id} ({s.strength}): {s.description} Indirect cues: {'; '.join(s.indirect_cues[:2])}"
            for s in signals
        )
        return (
            f"Analyze this {source_type} excerpt for company '{company}' and identify any INDIRECT "
            f"(implied) Stockly buying signals. Return ONLY a JSON array of objects with keys: "
            f"signal_id, match_type ('indirect'), evidence_quote (MUST be copied word-for-word from the text), "
            f"confidence (0.0-1.0), reason (one concise sentence).\n\n"
            f"If there is no clear manufacturing inventory/supply-planning pain, return [].\n\n"
            f"SIGNAL CATALOG:\n{catalog}\n\n"
            f"SOURCE TEXT:\n{excerpt}"
        )

    @staticmethod
    def _parse_json_array(raw: str) -> list[dict[str, Any]]:
        cleaned = raw.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            m = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
            if m:
                try:
                    parsed = json.loads(m.group(0))
                    return parsed if isinstance(parsed, list) else []
                except Exception:
                    return []
        return []

    def classify_indirect(
        self,
        company: str,
        source_type: str,
        excerpt: str,
        signals: list[SignalDefinition],
    ) -> tuple[list[dict[str, Any]], LLMUsage]:
        prompt = self.build_user_prompt(company, source_type, excerpt, signals)
        in_tok = count_tokens(SYSTEM_PROMPT_TEMPLATE + "\n" + prompt)

        if self.openai_key:
            from openai import OpenAI

            client = OpenAI(api_key=self.openai_key)
            resp = client.chat.completions.create(
                model=self.openai_model,
                temperature=0.0,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT_TEMPLATE},
                    {"role": "user", "content": prompt},
                ],
            )
            content = resp.choices[0].message.content or "[]"
            usage_obj = getattr(resp, "usage", None)
            actual_in = getattr(usage_obj, "prompt_tokens", in_tok) if usage_obj else in_tok
            actual_out = getattr(usage_obj, "completion_tokens", count_tokens(content)) if usage_obj else count_tokens(content)
            return self._parse_json_array(content), LLMUsage(
                provider="openai",
                model=self.openai_model,
                input_tokens=actual_in,
                output_tokens=actual_out,
                cost_usd=estimate_cost(self.openai_model, actual_in, actual_out),
            )

        if self.gemini_key:
            from google import genai

            client = genai.Client(api_key=self.gemini_key)
            resp = client.models.generate_content(
                model=self.gemini_model,
                contents=f"{SYSTEM_PROMPT_TEMPLATE}\n\n{prompt}",
            )
            content = resp.text or "[]"
            out_tok = count_tokens(content)
            return self._parse_json_array(content), LLMUsage(
                provider="gemini",
                model=self.gemini_model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                cost_usd=estimate_cost(self.gemini_model, in_tok, out_tok),
            )

        if self.ollama_model:
            resp = httpx.post(
                f"{self.ollama_url}/api/chat",
                json={
                    "model": self.ollama_model,
                    "stream": False,
                    "options": {"temperature": 0},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT_TEMPLATE},
                        {"role": "user", "content": prompt},
                    ],
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            content = (resp.json().get("message") or {}).get("content") or "[]"
            out_tok = count_tokens(content)
            return self._parse_json_array(content), LLMUsage(
                provider="ollama",
                model=self.ollama_model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                cost_usd=0.0,
            )

        return [], LLMUsage()
