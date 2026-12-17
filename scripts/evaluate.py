"""Produces the numbers for the demo.
  python -m scripts.evaluate live    # memory ON vs OFF on the 10 held-out live alerts (uses the seeded bank)
  python -m scripts.evaluate curve   # LEARNING CURVE: replay the 40 incidents in order into a fresh bank;
                                     # before each one, predict with the memory built so far, then retain it."""
import json, sys, time, warnings
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")
from rich.console import Console
from rich.table import Table
from backend.recall.agent import RecallAgent, public_alert
from backend.recall.llm import GroqLLM
from backend.recall.memory import HindsightMemory, NullMemory

# Heuristic grader: did the diagnosis identify the true root-cause family? (ground truth is never shown to the agent)
KEYWORDS = {
 "redis_eviction": ["redis", "eviction", "cache stampede", "maxmemory"],
 "db_pool": ["connection pool", "pool exhaust", "connection slots", "max_connections", "pgbouncer", "idle-in-transaction", "idle in transaction", "connections exhausted", "connection exhaustion"],
 "bad_deploy_config": ["bad deploy", "rollback", "configmap", "misconfig", "environment variable", "config validation", "bad release"],
 "tls_cert_expiry": ["certificate", "tls", "x509", "mtls", "cert-manager"],
 "disk_full_logs": ["disk", "no space", "logrotate", "log rotation", "ephemeral-storage", "unrotated"],
 "kafka_lag": ["kafka", "poison", "consumer lag", "dead-letter", "deserializ"],
 "memory_leak": ["memory leak", "leak", "oomkilled", "heap", "unbounded"],
 "dns_coredns": ["dns", "coredns", "ndots", "name resolution"],
}
def is_correct(diag, family):
    text = f"{diag.root_cause} {diag.recommended_fix}".lower()
    return any(k in text for k in KEYWORDS[family])

def runbook_ok(diag, inc):
    """Team-specific knowledge a generic model cannot guess: the exact runbook ID (e.g. RB-014)."""
    return inc["runbook"].split()[0].lower() in f"{diag.runbook} {diag.recommended_fix}".lower()

HIST_IDS = {i["incident_id"] for i in json.loads((ROOT / "data/incidents_history.json").read_text())}
def cites_real(diag):    return bool(diag.cited_incidents) and all(c in HIST_IDS for c in diag.cited_incidents)
def fabricated(diag):    return any(c not in HIST_IDS for c in diag.cited_incidents)

def handle(agent, alert):
    """Never let a transient LLM/rate-limit failure be scored as a wrong answer: wait and retry."""
    d = agent.handle(alert)
    for _ in range(6):
        if d.error and ("llm failed" in d.error or "memory recall failed" in d.error):
            time.sleep(25); d = agent.handle(alert)
    return d

console = Console()
NET_HINTS = ("getaddrinfo", "cannot connect", "connection", "timed out", "temporarily", "dns")

def resilient(fn, *a, tries=20, wait=30):
    """Survive Wi-Fi blips: retry network errors for up to ~10 minutes instead of crashing a long run."""
    for k in range(tries):
        try:
            return fn(*a)
        except Exception as e:
            if k == tries - 1 or not any(h in str(e).lower() for h in NET_HINTS):
                raise
            console.print(f"[yellow]network hiccup ({str(e)[:70]}), retrying in {wait}s[/]")
            time.sleep(wait)

mode = sys.argv[1] if len(sys.argv) > 1 else "live"
llm = GroqLLM()
out = {"mode": mode, "ran_at": datetime.utcnow().isoformat() + "Z", "rows": []}

if mode == "live":
    live = json.loads((ROOT / "data/incidents_live.json").read_text())
    mem_on, mem_off = HindsightMemory(), NullMemory()
    t = Table(title="Memory ON vs OFF on held-out live alerts")
    for c in ["Alert", "Truth", "OFF cause", "ON cause", "OFF runbook", "ON runbook", "ON real cites"]: t.add_column(c)
    on_ok = off_ok = on_rb = off_rb = on_cite = 0
    for inc in live:
        alert = public_alert(inc)
        d_off = handle(RecallAgent(mem_off, llm), alert); time.sleep(0.6)
        d_on = handle(RecallAgent(mem_on, llm), alert); time.sleep(0.6)
        ok_off, ok_on = is_correct(d_off, inc["family"]), is_correct(d_on, inc["family"])
        rb_off, rb_on = runbook_ok(d_off, inc), runbook_ok(d_on, inc)
        off_ok += ok_off; on_ok += ok_on; off_rb += rb_off; on_rb += rb_on; on_cite += cites_real(d_on)
        yn = lambda b: "Y" if b else "N"
        t.add_row(inc["incident_id"], inc["family"], yn(ok_off), yn(ok_on), yn(rb_off), yn(rb_on), yn(cites_real(d_on)))
        out["rows"].append({"incident": inc["incident_id"], "family": inc["family"],
                            "off": d_off.to_dict() | {"correct": ok_off, "runbook_ok": rb_off},
                            "on": d_on.to_dict() | {"correct": ok_on, "runbook_ok": rb_on}})
    n = len(live)
    out["summary"] = {"n": n, "off_cause_acc": off_ok / n, "on_cause_acc": on_ok / n,
                      "off_runbook_acc": off_rb / n, "on_runbook_acc": on_rb / n, "on_real_citation_rate": on_cite / n}
    console.print(t)
    console.print(f"[bold]Root cause   OFF {off_ok}/{n}  ON {on_ok}/{n}[/]")
    console.print(f"[bold]Right runbook OFF {off_rb}/{n}  ON {on_rb}/{n}   (team-specific knowledge)[/]")
    console.print(f"[bold]ON cites real past incidents in {on_cite}/{n} alerts[/]")

elif mode == "curve":
    hist = sorted(json.loads((ROOT / "data/incidents_history.json").read_text()), key=lambda i: i["resolved_at"])
    PART = ROOT / "data/results_curve.partial.json"       # progress is saved after EVERY incident
    if "--resume" in sys.argv and PART.exists():
        st = json.loads(PART.read_text()); bank_id, out["rows"] = st["bank_id"], st["rows"]
        console.print(f"[cyan]Resuming from incident #{len(out['rows']) + 1} in bank {bank_id}[/]")
    else:
        bank_id = f"recall-curve-{int(time.time())}"
    mem = HindsightMemory(bank_id=bank_id)
    resilient(mem.ensure_bank)
    agent = RecallAgent(mem, llm)
    hits, rbs = [], []
    for i, inc in enumerate(hist, 1):
        if i <= len(out["rows"]):                          # already done in a previous run
            hits.append(out["rows"][i - 1]["correct"]); rbs.append(out["rows"][i - 1]["runbook_ok"]); continue
        d = resilient(handle, agent, public_alert(inc)); ok = is_correct(d, inc["family"]); hits.append(ok)
        rb = runbook_ok(d, inc); rbs.append(rb)
        out["rows"].append({"n_memories_before": i - 1, "incident": inc["incident_id"], "family": inc["family"],
                            "correct": ok, "runbook_ok": rb, "confidence": d.confidence, "cited": d.cited_incidents, "error": d.error})
        resilient(mem.retain_incident, inc)                # LEARN: the resolved incident joins memory
        PART.write_text(json.dumps({"bank_id": bank_id, "rows": out["rows"]}))   # checkpoint
        w = rbs[-8:]
        console.print(f"#{i:02d} {inc['incident_id']} {inc['family']:<18} cause {'OK ' if ok else 'MISS'} runbook {'OK ' if rb else 'MISS'} rolling-8 runbook acc {sum(w)/len(w):.0%}")
        time.sleep(0.4)
    q = len(hits) // 4
    out["summary"] = {"first_quarter_runbook_acc": sum(rbs[:q]) / q, "last_quarter_runbook_acc": sum(rbs[-q:]) / q,
                      "first_quarter_cause_acc": sum(hits[:q]) / q, "last_quarter_cause_acc": sum(hits[-q:]) / q, "n": len(hits)}
    console.print(f"[bold]Right-runbook rate: first {q} incidents {sum(rbs[:q])/q:.0%}  ->  last {q} incidents {sum(rbs[-q:])/q:.0%}[/]")
else:
    sys.exit("usage: python -m scripts.evaluate [live|curve]")

(ROOT / "data").mkdir(exist_ok=True)
(ROOT / f"data/results_{mode}.json").write_text(json.dumps(out, indent=2))
print(f"Saved data/results_{mode}.json")

for _m in ("mem_on", "mem"):
    _o = globals().get(_m)
    if _o is not None and hasattr(_o, "close"):
        _o.close()
