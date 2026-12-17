"""Try the agent on one live alert.
   python -m scripts.run_agent 0            # memory ON
   python -m scripts.run_agent 0 --no-memory  # memory OFF (generic agent)"""
import argparse, json, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
warnings.filterwarnings("ignore")
from rich.console import Console
from rich.panel import Panel
from backend.recall.agent import RecallAgent, public_alert
from backend.recall.llm import GroqLLM
from backend.recall.memory import HindsightMemory, NullMemory

ap = argparse.ArgumentParser()
ap.add_argument("index", type=int, nargs="?", default=0)
ap.add_argument("--no-memory", action="store_true")
a = ap.parse_args()

live = json.loads((Path(__file__).resolve().parent.parent / "data/incidents_live.json").read_text())
inc = live[a.index]
alert = public_alert(inc)
mem = NullMemory() if a.no_memory else HindsightMemory()
d = RecallAgent(mem, GroqLLM()).handle(alert)
c = Console()
c.print(Panel(f"[bold]{alert['service']}[/] {alert['severity']}\n{alert['symptom']}\n" + "\n".join(alert["log_excerpt"]),
              title=f"ALERT {alert['incident_id']}", border_style="red"))
c.print(Panel("\n".join(f"- {m[:160]}" for m in d.memories_used[:5]) or "(none: memory is OFF or empty)",
              title=f"MEMORY RECALLED ({len(d.memories_used)}) in {d.recall_latency_ms} ms", border_style="cyan"))
c.print(Panel(f"[bold]Root cause:[/] {d.root_cause}  (confidence {d.confidence:.0%})\n[bold]Fix:[/] {d.recommended_fix}\n"
              f"[bold]Avoid:[/] {d.avoid}\n[bold]Cites:[/] {d.cited_incidents}   [bold]Runbook:[/] {d.runbook}\n{d.reasoning}",
              title=f"DIAGNOSIS ({'memory OFF' if a.no_memory else 'memory ON'})", border_style="green"))
c.print(f"[dim](ground truth: {inc['root_cause']})  error={d.error}[/]")
if hasattr(mem, "close"): mem.close()
