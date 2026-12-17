"""The Recall incident-response agent.

Pipeline (deterministic recall-first, so memory is ALWAYS consulted and visible):
  alert -> build query -> Hindsight recall -> LLM diagnosis (JSON) -> structured result
The same agent runs with HindsightMemory (ON) or NullMemory (OFF) for the before/after demo.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field, asdict

SYSTEM = """You are Recall, an expert on-call incident response agent for a platform engineering team.
Given a new production alert and (optionally) memories of PAST incidents, diagnose the most likely root cause
and recommend a fix.

Rules:
- If past-incident memories are provided, ground your answer in them and cite incident IDs (e.g. INC-2007).
- If a past fix FAILED for the same root cause, put it in "avoid" and do not recommend it.
- If you have no relevant memory, give a best-effort generic diagnosis and set confidence low.
- If any memory mentions a runbook ID (format RB-###), put exactly that ID in "runbook". Never invent runbook IDs or URLs.
- Never invent incident IDs.
Respond with ONE JSON object only, with keys:
"root_cause" (string), "confidence" (0-1 number), "recommended_fix" (string, concrete steps),
"avoid" (list of strings), "cited_incidents" (list of incident IDs), "runbook" (string or null),
"reasoning" (1-2 sentences)."""


MAX_HOP1_IN_PROMPT = 12   # best-ranked memories from the first recall
MAX_HOP2_IN_PROMPT = 8    # extra memories from the targeted second recall


def public_alert(inc: dict) -> dict:
    """What an on-call engineer would actually see at alert time. NO root cause / resolution leakage."""
    return {k: inc[k] for k in ("incident_id", "service", "severity", "opened_at", "symptom", "log_excerpt")}


def alert_to_query(alert: dict) -> str:
    return f"{alert['symptom']} Logs: {' | '.join(alert['log_excerpt'])} Service: {alert['service']}"


@dataclass
class Diagnosis:
    root_cause: str = ""
    confidence: float = 0.0
    recommended_fix: str = ""
    avoid: list = field(default_factory=list)
    cited_incidents: list = field(default_factory=list)
    runbook: str | None = None
    reasoning: str = ""
    memories_used: list = field(default_factory=list)   # powers the "memory inspector" panel in the UI
    hop2_memories: list = field(default_factory=list)   # extra memories found by the 2nd, targeted recall
    recall_latency_ms: int = 0
    total_latency_ms: int = 0
    memory_mode: str = "none"
    error: str | None = None

    def to_dict(self): return asdict(self)


class RecallAgent:
    def __init__(self, memory, llm):
        self.memory, self.llm = memory, llm

    def handle(self, alert: dict, max_memory_tokens: int = 2048) -> Diagnosis:
        t0 = time.time()
        d = Diagnosis(memory_mode=getattr(self.memory, "name", "none"))
        try:
            rec = self.memory.recall(alert_to_query(alert), max_tokens=max_memory_tokens)
            d.memories_used = [m.text for m in rec.memories]
            d.recall_latency_ms = rec.latency_ms
        except Exception as e:           # memory outage must never take the agent down
            d.error = f"memory recall failed: {e}"
        def ask(memories):
            mem_block = ("\n".join(f"- {t}" for t in memories)
                         if memories else "NONE. You have no memory of past incidents.")
            user = (f"NEW ALERT\nService: {alert['service']} | Severity: {alert['severity']}\n"
                    f"Symptom: {alert['symptom']}\nLog excerpt:\n" +
                    "\n".join(f"  {l}" for l in alert["log_excerpt"]) +
                    f"\n\nPAST INCIDENT MEMORIES:\n{mem_block}")
            return self.llm.complete_json(SYSTEM, user)

        def apply(out):
            d.root_cause = str(out.get("root_cause", ""))
            d.confidence = float(out.get("confidence", 0) or 0)
            d.recommended_fix = str(out.get("recommended_fix", ""))
            d.avoid = list(out.get("avoid") or [])
            d.cited_incidents = list(out.get("cited_incidents") or [])
            d.runbook = out.get("runbook")
            d.reasoning = str(out.get("reasoning", ""))

        try:
            hop1 = list(d.memories_used)
            out = ask(hop1[:MAX_HOP1_IN_PROMPT])
            apply(out)
            # HOP 2: now that we have a hypothesis, ask memory specifically how THIS root cause was resolved
            # (which runbook, which fix worked, which failed). Skipped when memory is off/empty.
            if d.memories_used and d.root_cause:
                try:
                    rec2 = self.memory.recall(
                        f"Which runbook ID and fix resolved incidents caused by: {d.root_cause}? "
                        f"Which fixes failed?", max_tokens=max_memory_tokens)
                    seen = set(d.memories_used)
                    extra = [m.text for m in rec2.memories if m.text not in seen]
                    d.hop2_memories = extra
                    d.recall_latency_ms += rec2.latency_ms
                    if extra:
                        d.memories_used = d.memories_used + extra
                        apply(ask(hop1[:MAX_HOP1_IN_PROMPT] + extra[:MAX_HOP2_IN_PROMPT]))
                except Exception as e:
                    d.error = (d.error + "; " if d.error else "") + f"hop2 failed: {e}"
        except Exception as e:
            d.error = (d.error + "; " if d.error else "") + f"llm failed: {e}"
        d.total_latency_ms = int((time.time() - t0) * 1000)
        return d
