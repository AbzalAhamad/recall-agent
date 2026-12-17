"""Memory layer: the ONLY module that talks to Hindsight.

Design: memory is the star, so everything flows through two interchangeable
backends with an identical interface:
  * HindsightMemory - real persistent memory (retain / recall / reflect)
  * NullMemory      - "memory OFF" control, powers the split-screen before/after demo
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from . import config

MISSION = (
    "I am Recall, an on-call incident response memory for a platform engineering team. "
    "I remember every incident: symptoms, log signatures, root causes, which fixes FAILED "
    "and which WORKED, time-to-resolve, and runbooks used. I prioritise fixes that have "
    "worked repeatedly, warn about fixes that previously failed, and cite the incident IDs "
    "I am drawing on."
)
DIRECTIVES = [
    "Always cite incident IDs (e.g. INC-2007) when recalling a past incident.",
    "Never recommend a remediation that previously failed for the same root cause without flagging it.",
    "Never invent incidents that are not in memory.",
]


@dataclass
class Recalled:
    text: str
    type: str = "world"
    score: float | None = None


@dataclass
class RecallResult:
    memories: list[Recalled] = field(default_factory=list)
    latency_ms: int = 0


class Memory(Protocol):
    name: str
    def retain_incident(self, inc: dict) -> None: ...
    def retain_runbook(self, runbook: str, root_cause: str) -> None: ...
    def retain_outcome(self, incident_id: str, worked: bool, fix: str, minutes: int | None, note: str = "") -> None: ...
    def recall(self, query: str, max_tokens: int = 2048) -> RecallResult: ...
    def reflect(self, query: str) -> str: ...


def incident_to_document(inc: dict) -> str:
    """Narrative form: Hindsight extracts typed facts + entities from prose far better than raw JSON."""
    failed = "; ".join(inc["failed_attempts"]) or "none"
    rb_id, _, rb_title = inc["runbook"].partition(" ")
    return (
        f"Runbook {rb_id} ({rb_title}) was the runbook used to resolve incident {inc['incident_id']}, "
        f"whose root cause was: {inc['root_cause']}. "
        f"Incident {inc['incident_id']} ({inc['severity']}) on service {inc['service']}. "
        f"Symptom: {inc['symptom']}. "
        f"Log signatures: {' | '.join(inc['log_excerpt'])}. "
        f"Root cause: {inc['root_cause']}. "
        f"Fixes that FAILED: {failed}. "
        f"Fix that WORKED: {inc['resolution']}. "
        f"Runbook used: {inc['runbook']}. "
        f"Time to resolve: {inc['time_to_resolve_min']} minutes. Responder: {inc['responder']}. "
        f"{inc['postmortem_note']}"
    )


def _with_retry(fn, attempts: int = 3, base: float = 0.8):
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            if i == attempts - 1:
                raise
            time.sleep(base * (2 ** i))


class HindsightMemory:
    name = "hindsight"

    def __init__(self, bank_id: str | None = None, client: Any | None = None):
        self.bank_id = bank_id or config.BANK_ID
        if client is None:
            from hindsight_client import Hindsight
            kwargs = {"base_url": config.HINDSIGHT_BASE_URL}
            if config.HINDSIGHT_API_KEY:
                kwargs["api_key"] = config.HINDSIGHT_API_KEY
            client = Hindsight(**kwargs)
        self.client = client

    def ensure_bank(self) -> None:
        """Create the bank with mission + directives. Idempotent and tolerant of SDK version differences."""
        try:
            self.client.create_bank(bank_id=self.bank_id, name="Recall On-Call Memory",
                                    mission=MISSION, directives=DIRECTIVES)
        except TypeError:
            try:
                self.client.create_bank(bank_id=self.bank_id, name="Recall On-Call Memory")
            except Exception:
                pass
        except Exception:
            pass  # already exists

    def retain_incident(self, inc: dict) -> None:
        ts = datetime.fromisoformat(inc["resolved_at"].rstrip("Z"))
        content = incident_to_document(inc)
        base = dict(bank_id=self.bank_id, content=content)
        rich = dict(base, context=f"incident-postmortem {inc['severity']}", timestamp=ts,
                    document_id=inc["incident_id"],
                    tags=[f"service:{inc['service']}", f"sev:{inc['severity']}"])
        try:
            _with_retry(lambda: self.client.retain(**rich))
        except TypeError:   # older SDK without some kwargs
            _with_retry(lambda: self.client.retain(**base))

    def retain_runbook(self, runbook: str, root_cause: str) -> None:
        """Team knowledge: which runbook handles which root cause. Stored as its own self-contained memory."""
        rb_id, _, rb_title = runbook.partition(" ")
        content = (f"Our team's runbook for '{root_cause}' is {rb_id} ({rb_title}). "
                   f"When an incident shows this root cause, follow runbook {rb_id}.")
        _with_retry(lambda: self.client.retain(bank_id=self.bank_id, content=content,
                                               context="runbook-knowledge", document_id=f"runbook-{rb_id}"))

    def retain_outcome(self, incident_id, worked, fix, minutes, note=""):
        """The feedback loop: engineers mark a suggested fix as worked/failed. This is how the agent LEARNS."""
        verdict = "WORKED" if worked else "FAILED"
        mins = f" Resolved in {minutes} minutes." if minutes is not None else ""
        content = (f"Outcome for {incident_id}: the suggested fix '{fix}' {verdict}.{mins} "
                   f"{note}".strip())
        _with_retry(lambda: self.client.retain(
            bank_id=self.bank_id, content=content, context="engineer-feedback",
            document_id=f"{incident_id}-outcome-{int(time.time())}"))

    def recall(self, query: str, max_tokens: int = 2048) -> RecallResult:
        t0 = time.time()
        res = _with_retry(lambda: self.client.recall(bank_id=self.bank_id, query=query, max_tokens=max_tokens))
        mems = [Recalled(text=r.text, type=getattr(r, "type", "world")) for r in res.results]
        return RecallResult(memories=mems, latency_ms=int((time.time() - t0) * 1000))

    def close(self) -> None:
        fn = getattr(self.client, "close", None)
        if callable(fn):
            try: fn()
            except Exception: pass

    def reflect(self, query: str) -> str:
        ans = _with_retry(lambda: self.client.reflect(bank_id=self.bank_id, query=query))
        return getattr(ans, "text", str(ans))


class NullMemory:
    """Memory OFF. Same interface, remembers nothing. The generic-agent control for the demo."""
    name = "none"
    def retain_incident(self, inc): pass
    def retain_runbook(self, *a, **k): pass
    def retain_outcome(self, *a, **k): pass
    def recall(self, query, max_tokens=2048): return RecallResult()
    def reflect(self, query): return ""
