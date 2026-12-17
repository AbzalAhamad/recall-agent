# Demo kit

## 60-second live pitch (judges)
**0:00** "Production is down at 2am. Any LLM can tell you Redis is out of memory. It cannot tell you what *your team* did last time."
**0:10** Open http://localhost:8000. Pick **LIVE-2040** (the Redis alert). Click **Run incident**.
**0:20** Point at the left panel: "No memory. Generic advice. It invented a runbook link." (red badge)
**0:30** Point at the right panel: "Hindsight memory. It cites INC-2035 and INC-2031, names runbook **RB-014**, and warns that restarting pods already failed once."
**0:40** Scroll to the **memory inspector**: "Here is exactly what it recalled. Purple ones came from a second, targeted lookup."
**0:48** Click **Worked**: "That outcome is retained in Hindsight. It learns from every incident."
**0:53** Scroll to the charts: "On held-out alerts: right runbook 0 out of 10 without memory, 10 out of 10 with it. And the learning curve starts at zero and climbs as memory grows."
**0:58** "Same model, same prompt. The only difference is Hindsight."

## 3-minute video script (cues)
1. **Intro, 30s.** Face cam plus README on screen. "I'm [name]. I built Recall, an on-call agent that remembers every outage."
2. **Problem, 30s.** Run LIVE-2040. Show the left panel only: generic advice, invented runbook URL.
3. **Demo, 2 min.** Right panel: cited incidents, verified runbook badge, avoid list. Open the memory inspector. Click Worked. Show `memory.py` (`retain_incident`, `retain_outcome`) and `agent.py` (the two recall calls). Open the Hindsight dashboard, `recall-oncall-v2`, Constellation view. Show the learning-curve chart.
4. **Takeaway, 30s.** "What surprised me: the root cause was never the hard part. Team knowledge was. And the first time a failure type appears, it honestly misses. The second time it remembers."

## If something fails on stage
- Click **Replay saved run**. It works with no internet and shows the saved benchmark result for that alert. The page also does this automatically when a live call fails.
- Keep the Hindsight dashboard and `results_live.json` open in tabs as a backup.
- Say plainly that you are showing a saved run. Judges respect that.

## Likely judge questions
- **"The root cause was right without memory too."** Yes, when logs name the tech. The measured gap is team-specific knowledge: runbooks, past incidents, failed fixes.
- **"Is the data real?"** Synthetic, generated to look like real incidents. The mechanism is what we test.
- **"How does it improve over time?"** Resolved incidents and Worked/Failed feedback are retained, and the learning curve shows accuracy rising from an empty bank.
- **"What if the LLM or Hindsight is down?"** The agent catches both, retries and falls back across models. The UI falls back to the saved run.
- **"What's next?"** Real alert ingestion (PagerDuty/Slack), `reflect` for periodic post-mortem summaries, and per-team banks.
