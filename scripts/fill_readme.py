"""Fill the results section of README.md from data/results_live.json and data/results_curve.json.
   python -m scripts.fill_readme"""
import json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START, END = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
pct = lambda x: f"{round(x * 100)}%"


def live_block(live: dict) -> str:
    rows = live["rows"]; n = len(rows)
    s = lambda f: sum(1 for r in rows if f(r))
    off_c, on_c = s(lambda r: r["off"]["correct"]), s(lambda r: r["on"]["correct"])
    off_r, on_r = s(lambda r: r["off"]["runbook_ok"]), s(lambda r: r["on"]["runbook_ok"])
    cites = s(lambda r: r["on"]["cited_incidents"])
    return (f"**Held-out live alerts (n={n}), same agent, memory OFF vs ON**\n\n"
            "| Metric | Memory OFF | Memory ON |\n|---|---|---|\n"
            f"| Identified the right root cause | {off_c}/{n} | {on_c}/{n} |\n"
            f"| Gave the team's exact runbook ID | {off_r}/{n} | {on_r}/{n} |\n"
            f"| Cited past incidents | n/a | {cites}/{n} |\n")


def errored(r: dict) -> bool:
    """A step where the LLM call failed (rate limit / network) is an infrastructure failure, not a wrong answer.
    Real answers always have confidence > 0; failed steps come back empty with confidence 0."""
    return bool(r.get("error")) or r.get("confidence", 1) == 0


def curve_block(curve: dict) -> str:
    rows = curve["rows"]; n = len(rows)
    bands = [rows[i:i + 10] for i in range(0, n, 10)]
    lines = ["**Learning curve: the agent starts with an empty bank and learns one incident at a time**\n",
             "| Incidents seen so far | Right runbook | Right root cause | Answers scored |", "|---|---|---|---|"]
    skipped = 0
    for b, band in enumerate(bands):
        ok = [r for r in band if not errored(r)]; skipped += len(band) - len(ok)
        lo, hi = b * 10, b * 10 + len(band) - 1
        if not ok:
            lines.append(f"| {lo} to {hi} | n/a | n/a | 0/{len(band)} |"); continue
        rb = sum(1 for r in ok if r["runbook_ok"]) / len(ok)
        rc = sum(1 for r in ok if r["correct"]) / len(ok)
        lines.append(f"| {lo} to {hi} | {pct(rb)} | {pct(rc)} | {len(ok)}/{len(band)} |")
    out = "\n".join(lines) + "\n"
    # first sighting vs repeat: a failure type with no history cannot be recalled; one seen before should be
    seen, first, rep = set(), [], []
    for r in rows:
        fam = r.get("family")
        if not errored(r):
            (rep if fam in seen else first).append(r)
        seen.add(fam)          # the incident is retained into memory either way
    if first and rep:
        f_ok = sum(1 for r in first if r["runbook_ok"]); r_ok = sum(1 for r in rep if r["runbook_ok"])
        out += (f"\n**First time the agent saw a failure type:** right runbook in {f_ok}/{len(first)} "
                f"(nothing in memory to recall). **Failure types it had seen before:** {r_ok}/{len(rep)} "
                f"({pct(r_ok / len(rep))}).\n")
    if skipped:
        out += (f"\n_{skipped} of {n} steps were excluded: the LLM call failed (rate limit or network), "
                f"so there was no answer to score._\n")
    return out


def render(live: dict | None, curve: dict | None) -> str:
    parts = []
    if live: parts.append(live_block(live))
    if curve: parts.append(curve_block(curve))
    return "\n".join(parts) or "_Run `python -m scripts.evaluate live` and `python -m scripts.evaluate curve`, then `python -m scripts.fill_readme`._\n"


def main():
    load = lambda k: json.loads((ROOT / f"data/results_{k}.json").read_text()) if (ROOT / f"data/results_{k}.json").exists() else None
    block = render(load("live"), load("curve"))
    p = ROOT / "README.md"; text = p.read_text(encoding="utf-8")
    new = re.sub(re.escape(START) + ".*?" + re.escape(END), lambda m: f"{START}\n{block}\n{END}", text, flags=re.S)
    p.write_text(new, encoding="utf-8"); print("README results section updated.")


if __name__ == "__main__":
    main()
