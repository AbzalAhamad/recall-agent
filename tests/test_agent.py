import json
from pathlib import Path
from backend.recall.agent import RecallAgent, public_alert, alert_to_query
from backend.recall.llm import parse_json
from backend.recall.memory import NullMemory, RecallResult, Recalled

ROOT = Path(__file__).resolve().parent.parent
LIVE = json.loads((ROOT / "data/incidents_live.json").read_text())

class FakeLLM:
    def __init__(self): self.seen = None
    def complete_json(self, system, user):
        self.seen = user
        return {"root_cause": "Redis eviction", "confidence": 0.8, "recommended_fix": "raise maxmemory",
                "avoid": ["restart pods"], "cited_incidents": ["INC-2001"], "runbook": "RB-014", "reasoning": "x"}

class BoomLLM:
    def complete_json(self, *a): raise RuntimeError("groq down")

class BoomMemory:
    name = "hindsight"
    def recall(self, *a, **k): raise RuntimeError("memory down")

class OneMemory:
    name = "hindsight"
    def recall(self, q, max_tokens=0): return RecallResult([Recalled("Incident INC-2001 redis fix")], 12)

def test_public_alert_leaks_no_ground_truth():
    a = public_alert(LIVE[0])
    assert "root_cause" not in a and "resolution" not in a and "family" not in a

def test_memory_is_injected_into_prompt():
    llm = FakeLLM(); d = RecallAgent(OneMemory(), llm).handle(public_alert(LIVE[0]))
    assert "INC-2001 redis fix" in llm.seen and d.memories_used and d.cited_incidents == ["INC-2001"]

def test_memory_off_says_no_memory():
    llm = FakeLLM(); RecallAgent(NullMemory(), llm).handle(public_alert(LIVE[0]))
    assert "NONE" in llm.seen

def test_memory_outage_does_not_crash_agent():
    d = RecallAgent(BoomMemory(), FakeLLM()).handle(public_alert(LIVE[0]))
    assert d.root_cause and "memory recall failed" in d.error

def test_llm_outage_returns_error_not_exception():
    d = RecallAgent(OneMemory(), BoomLLM()).handle(public_alert(LIVE[0]))
    assert "llm failed" in d.error

def test_parse_json_handles_think_and_fences():
    assert parse_json('<think>hmm</think>```json\n{"a": 1}\n```')["a"] == 1

class ManyMemory:
    name = "hindsight"
    def recall(self, q, max_tokens=0):
        return RecallResult([Recalled(f"memory number {i}") for i in range(50)], 5)

def test_prompt_is_capped_but_inspector_keeps_all():
    llm = FakeLLM(); d = RecallAgent(ManyMemory(), llm).handle(public_alert(LIVE[0]))
    assert llm.seen.count("\n- memory number") <= 12        # LLM sees only the best 12 (first hop)
    assert len(d.memories_used) == 50                        # UI memory inspector still shows everything
