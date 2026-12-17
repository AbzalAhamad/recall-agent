# Recall: an on-call agent that remembers every outage

Production is down. A generic LLM can tell you "Redis ran out of memory". It cannot tell you that **your team** fixed this exact failure in 12 minutes last March with runbook RB-014, or that **restarting the pods already failed twice**. Recall can, because it uses [Hindsight](https://github.com/vectorize-io/hindsight) as persistent agent memory.

The same alert goes to two agents side by side: one with no memory, one with Hindsight. The memory agent cites real past incidents and the right runbook, and warns about fixes that failed before. Engineers mark a fix as worked or failed, and Recall retains that outcome, so the next incident benefits.

## Results

<!-- RESULTS:START -->
**Held-out live alerts (n=10), same agent, memory OFF vs ON**

| Metric | Memory OFF | Memory ON |
|---|---|---|
| Identified the right root cause | 10/10 | 10/10 |
| Gave the team's exact runbook ID | 0/10 | 10/10 |
| Cited past incidents | n/a | 10/10 |

**Learning curve: the agent starts with an empty bank and learns one incident at a time**

| Incidents seen so far | Right runbook | Right root cause | Answers scored |
|---|---|---|---|
| 0 to 9 | 40% | 100% | 10/10 |
| 10 to 19 | 70% | 100% | 10/10 |
| 20 to 29 | 80% | 100% | 10/10 |
| 30 to 39 | 100% | 100% | 7/10 |

**First time the agent saw a failure type:** right runbook in 0/8 (nothing in memory to recall). **Failure types it had seen before:** 26/29 (90%).

_3 of 40 steps were excluded: the LLM call failed (rate limit or network), so there was no answer to score._

<!-- RESULTS:END -->

**How to read this honestly.** A generic model already names the root cause when the logs mention the technology, so that row is a tie. The difference is *team-specific knowledge*: runbook IDs, past incidents and failed fixes, which no model can guess. Without memory it invented runbook links such as `runbooks.company.com/redis-oom`. The first time a new failure type appears, the agent has nothing to recall and misses; from the second time on it remembers.

## Architecture

```mermaid
flowchart LR
  A[New alert] --> G[Recall agent]
  G -->|1. recall: symptom and logs| H[(Hindsight memory bank)]
  H -->|similar past incidents| G
  G -->|2. targeted recall: runbook and fixes for my hypothesis| H
  G --> L[Groq LLM, JSON output]
  L --> D[Diagnosis: root cause, fix, runbook, cited incidents, fixes to avoid]
  D --> E[Engineer feedback: worked or failed]
  E -->|retain outcome| H
```

## How Hindsight memory is used

| Hindsight capability | What Recall does with it | Where |
|---|---|---|
| **Memory bank with mission and directives** | A bank per team. The mission tells Hindsight to track failed vs worked fixes and runbooks. Directives forbid inventing incidents. | `memory.py` `ensure_bank` |
| **retain** (incidents) | Each resolved incident is written as a narrative post-mortem with `document_id`, timestamp and tags. Hindsight extracts facts, entities and relations from it. | `retain_incident` |
| **retain** (runbook knowledge) | Runbook-to-root-cause mappings stored as their own memories, so they can be recalled directly. | `retain_runbook` |
| **retain** (feedback loop) | The Worked/Failed buttons write the outcome back, so memory improves with use. | `retain_outcome`, `/api/feedback` |
| **recall, two hops** | Hop 1 searches by symptom and logs. Hop 2 asks memory how the *hypothesised* root cause was resolved and which fixes failed. | `agent.py` `handle` |
| **Memory OFF control** | `NullMemory` has the same interface and remembers nothing. It powers the side-by-side comparison. | `memory.py` |

Not used: Hindsight `reflect` is wrapped in `memory.py` but the agent does not call it yet.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # Windows: copy .env.example .env, then fill in the three keys
python -m scripts.smoke_test      # proves your Hindsight connection
python -m scripts.seed_memory     # loads 40 incidents + 8 runbook mappings
python -m uvicorn backend.recall.api:app --port 8000     # open http://localhost:8000
```

Other commands: `python -m scripts.run_agent 0` (one alert in the terminal), `python -m scripts.evaluate live`, `python -m scripts.evaluate curve [--resume]`, `python -m scripts.fill_readme`, `python -m pytest -q`.

You need a Hindsight API key and URL ([Hindsight Cloud](https://ui.hindsight.ai) or [self-hosted](https://hindsight.vectorize.io/)) and a Groq API key.

## Engineering notes

- **LLM failures are expected.** `llm.py` repairs broken JSON, retries rate limits with backoff, skips retired models immediately and falls back across models. Memory or LLM outages never crash the agent.
- **No ground-truth leakage.** The agent only sees what an on-call engineer sees at alert time. A test enforces it.
- **Demo safety net.** If a live call fails, the UI replays the saved benchmark run for that alert.
- **Long runs survive Wi-Fi drops.** The learning-curve run checkpoints after every incident and retries network errors.

## Band

Band desktop was installed and used to create an agent, a team and a room (Recall War Room) for the project. The product itself runs on Hindsight and Groq.

## Limitations

- The incident data is **synthetic**: 40 incidents over 8 recurring failure types. Real incidents are messier, so these numbers show the mechanism, not production accuracy.
- The grader is a **keyword and exact-runbook-ID heuristic**, and the held-out set is only 10 alerts.
- Recurring failure types make recall easy by design. Novel failures are not benchmarked.
- LLM answers vary slightly between runs.
