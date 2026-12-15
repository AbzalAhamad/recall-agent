"""Run FIRST. Proves your keys + Hindsight connection work before we build on them."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.recall.memory import HindsightMemory

m = HindsightMemory(bank_id="recall-smoke-test")
m.ensure_bank()
m.client.retain(bank_id=m.bank_id, content="Incident INC-0: Redis OOM on checkout-api was fixed by raising maxmemory to 8GB.")
r = m.recall("redis out of memory on checkout")
print("RECALL OK:" if r.memories else "NO RESULTS (retain may still be processing, retry in a few seconds)")
for x in r.memories[:3]:
    print(" -", x.text)
