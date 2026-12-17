"""Groq LLM wrapper, built for the failure modes the hackathon doc warns about:
function-calling / JSON errors, rate limits and retired models. We avoid native tool-calling for the core path
(memory recall is deterministic code) and use JSON output with parsing repair, model fallback and smart retries."""
from __future__ import annotations
import json, re, time
from . import config

GROQ_URL = "https://api.groq.com/openai/v1"


def parse_json(text: str) -> dict:
    """Tolerant JSON extraction: strips <think> blocks and code fences, finds the outermost braces."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"```(?:json)?", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in model output")
    return json.loads(text[start:end + 1])


def _is_dead_model(e: Exception) -> bool:
    s = str(e).lower()
    return any(k in s for k in ("404", "does not exist", "model_not_found", "decommissioned", "no access"))


def _is_rate_limit(e: Exception) -> bool:
    s = str(e).lower()
    return "429" in s or "rate limit" in s or "rate_limit" in s


class GroqLLM:
    def __init__(self, client=None, models: list[str] | None = None):
        if client is None:
            from openai import OpenAI   # lazy import so tests don't need the package
            client = OpenAI(api_key=config.GROQ_API_KEY, base_url=GROQ_URL)
        self.client = client
        wanted = models or [config.LLM_MODEL, config.LLM_FALLBACK_MODEL, "openai/gpt-oss-20b"]
        self.models = list(dict.fromkeys(m for m in wanted if m))
        self.last_model = None
        self.sleep = time.sleep

    def complete_json(self, system: str, user: str) -> dict:
        errors = []
        for model in self.models:
            for attempt in range(3):
                try:
                    kwargs = dict(model=model, temperature=0.2, max_tokens=1000,
                                  messages=[{"role": "system", "content": system},
                                            {"role": "user", "content": user}])
                    if attempt == 0:
                        kwargs["response_format"] = {"type": "json_object"}
                    out = self.client.chat.completions.create(**kwargs).choices[0].message.content
                    self.last_model = model
                    return parse_json(out)
                except Exception as e:
                    errors.append(f"{model}: {str(e)[:140]}")
                    if _is_dead_model(e):
                        break                       # retired model: don't waste retries, go to the next one
                    self.sleep(6 * (attempt + 1) if _is_rate_limit(e) else 1.5 * (attempt + 1))
        raise RuntimeError("All models failed: " + " | ".join(errors[-4:]))
