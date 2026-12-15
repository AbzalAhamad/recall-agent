import json
from pathlib import Path
from types import SimpleNamespace
from backend.recall.memory import HindsightMemory, NullMemory, incident_to_document

ROOT = Path(__file__).resolve().parent.parent

class FakeClient:
    def __init__(self): self.docs = []
    def create_bank(self, **kw): pass
    def retain(self, **kw): self.docs.append(kw["content"])
    def recall(self, bank_id, query, max_tokens=0):
        hits = [SimpleNamespace(text=d, type="world") for d in self.docs if "redis" in d.lower()]
        return SimpleNamespace(results=hits)

def test_incident_document_has_failed_and_worked():
    inc = json.loads((ROOT / "data/incidents_history.json").read_text())[0]
    doc = incident_to_document(inc)
    assert inc["incident_id"] in doc and "FAILED" in doc and "WORKED" in doc

def test_retain_and_recall_roundtrip():
    c = FakeClient(); m = HindsightMemory(bank_id="t", client=c)
    hist = json.loads((ROOT / "data/incidents_history.json").read_text())
    for inc in hist: m.retain_incident(inc)
    assert len(c.docs) == 40
    assert m.recall("redis").memories

def test_outcome_feedback_is_retained():
    c = FakeClient(); m = HindsightMemory(bank_id="t", client=c)
    m.retain_outcome("LIVE-1", False, "restart pods", 30)
    assert "FAILED" in c.docs[0]

def test_null_memory_remembers_nothing():
    assert NullMemory().recall("anything").memories == []
