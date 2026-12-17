"""Shows every step of the saved learning curve and flags likely LLM failures.  python -m scripts.inspect_curve"""
import json
from pathlib import Path
rows = json.loads((Path(__file__).resolve().parent.parent / "data/results_curve.json").read_text())["rows"]
bad = 0
print(f"{'#':>3} {'incident':<9} {'family':<18} cause runbook conf  cited  note")
for i, r in enumerate(rows, 1):
    fail = bool(r.get("error")) or r.get("confidence", 1) == 0
    bad += fail
    print(f"{i:>3} {r['incident']:<9} {r['family']:<18} {'OK  ' if r['correct'] else 'MISS'} {'OK  ' if r['runbook_ok'] else 'MISS'}    "
          f"{r.get('confidence', 0):.2f}  {len(r.get('cited', [])):>3}    {'<-- LLM FAILED (not scored)' if fail else ''}")
print(f"\n{bad} of {len(rows)} steps look like LLM failures; the rest are real answers.")
