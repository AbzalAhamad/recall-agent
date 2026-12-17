"""Seed Hindsight with the incident history. Usage: python -m scripts.seed_memory [--limit N]"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rich.progress import track
from backend.recall.memory import HindsightMemory

ap = argparse.ArgumentParser()
ap.add_argument("--limit", type=int, default=None, help="only seed the first N incidents")
args = ap.parse_args()

data = json.loads((Path(__file__).resolve().parent.parent / "data/incidents_history.json").read_text())
data = sorted(data, key=lambda i: i["resolved_at"])[: args.limit]
mem = HindsightMemory()
mem.ensure_bank()
for inc in track(data, description="Retaining incidents into Hindsight"):
    mem.retain_incident(inc)
runbooks = json.loads((Path(__file__).resolve().parent.parent / "data/runbooks.json").read_text())
for rb, root_cause in runbooks.items():
    mem.retain_runbook(rb, root_cause)
print(f"Retained {len(runbooks)} runbook mappings.")
mem.close()
print(f"Retained {len(data)} incidents into bank '{mem.bank_id}'. Memory is ready.")
