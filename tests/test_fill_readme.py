from scripts.fill_readme import render

def _live(): return {"rows": [{"off": {"correct": True, "runbook_ok": False}, "on": {"correct": True, "runbook_ok": True, "cited_incidents": ["INC-1"]}}] * 10}
def _curve(): return {"rows": [{"runbook_ok": i >= 20, "correct": True} for i in range(40)]}

def test_render_uses_real_numbers_only():
    out = render(_live(), _curve())
    assert "0/10" in out and "10/10" in out          # runbook OFF 0/10, ON 10/10
    assert "| 0 to 9 | 0% |" in out and "| 30 to 39 | 100% |" in out

def test_render_without_results_is_a_helpful_hint():
    assert "evaluate live" in render(None, None)

def test_failed_llm_steps_are_excluded_not_counted_as_wrong():
    rows = [{"runbook_ok": True, "correct": True, "confidence": 0.9} for _ in range(8)] + \
           [{"runbook_ok": False, "correct": False, "confidence": 0.0} for _ in range(2)]
    out = render(None, {"rows": rows})
    assert "| 0 to 9 | 100% | 100% | 8/10 |" in out and "2 of 10 steps were excluded" in out

def test_first_sighting_vs_repeat_stat():
    rows = [{"family": "a", "runbook_ok": False, "correct": True, "confidence": .9},
            {"family": "a", "runbook_ok": True, "correct": True, "confidence": .9},
            {"family": "b", "runbook_ok": False, "correct": True, "confidence": .9},
            {"family": "a", "runbook_ok": True, "correct": True, "confidence": .9}]
    out = render(None, {"rows": rows})
    assert "right runbook in 0/2" in out and "2/2" in out
