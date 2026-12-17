from types import SimpleNamespace
from backend.recall.llm import GroqLLM

def _resp(text): return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

class FakeClient:
    def __init__(self, script):
        self.calls = []; self.script = script
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
    def _create(self, **kw):
        self.calls.append(kw["model"]); step = self.script[len(self.calls) - 1]
        if isinstance(step, Exception): raise step
        return _resp(step)

def _llm(script, models=("a", "b")):
    llm = GroqLLM(client=FakeClient(script), models=list(models)); llm.sleep = lambda s: None; return llm

def test_dead_model_is_skipped_immediately():
    llm = _llm([Exception("Error code: 404 - model does not exist"), '{"x": 1}'])
    assert llm.complete_json("s", "u")["x"] == 1
    assert llm.client.calls == ["a", "b"] and llm.last_model == "b"

def test_rate_limit_retries_same_model():
    llm = _llm([Exception("429 rate limit"), '{"x": 2}'])
    assert llm.complete_json("s", "u")["x"] == 2 and llm.client.calls == ["a", "a"]

def test_garbled_json_retries_then_succeeds():
    llm = _llm(["not json at all", '```json\n{"x": 3}\n```'])
    assert llm.complete_json("s", "u")["x"] == 3

def test_all_failures_report_every_model():
    llm = _llm([Exception("404 gone")] * 2)
    try: llm.complete_json("s", "u"); assert False
    except RuntimeError as e: assert "a:" in str(e) and "b:" in str(e)
