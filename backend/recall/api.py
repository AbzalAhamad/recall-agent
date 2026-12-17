"""Recall web API. Run: python -m uvicorn backend.recall.api:app --port 8000  ->  http://localhost:8000"""
from __future__ import annotations
import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .agent import RecallAgent, public_alert
from .llm import GroqLLM
from .memory import HindsightMemory, NullMemory

ROOT = Path(__file__).resolve().parents[2]
app = FastAPI(title="Recall: incident response that remembers")
_S: dict = {}


def deps() -> dict:
    if not _S:
        _S.update(llm=GroqLLM(), on=HindsightMemory(), off=NullMemory())
    return _S


def live_incidents() -> list[dict]:
    return json.loads((ROOT / "data/incidents_live.json").read_text())


class DiagnoseReq(BaseModel):
    index: int
    memory: bool = True


class FeedbackReq(BaseModel):
    incident_id: str
    fix: str
    worked: bool
    minutes: int | None = None
    note: str = ""


@app.get("/")
def home():
    return FileResponse(ROOT / "frontend/index.html")


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/alerts")
def alerts():
    return [public_alert(i) for i in live_incidents()]


@app.post("/api/diagnose")
def diagnose(req: DiagnoseReq):
    inc = live_incidents()
    if not 0 <= req.index < len(inc):
        raise HTTPException(404, "unknown alert")
    s = deps()
    d = RecallAgent(s["on"] if req.memory else s["off"], s["llm"]).handle(public_alert(inc[req.index]))
    return {"memory": req.memory, "diagnosis": d.to_dict()}


@app.post("/api/feedback")
def feedback(req: FeedbackReq):
    """The learning loop: the engineer says whether the suggested fix worked; Hindsight retains the outcome."""
    try:
        deps()["on"].retain_outcome(req.incident_id, req.worked, req.fix, req.minutes, req.note)
    except Exception as e:
        raise HTTPException(502, f"memory write failed: {e}")
    return {"retained": True}


@app.get("/api/replay/{index}")
def replay(index: int):
    """Demo safety net: if Wi-Fi/Groq/Hindsight fails on stage, serve the saved benchmark run for this alert."""
    p = ROOT / "data/results_live.json"
    if not p.exists():
        raise HTTPException(404, "no saved results: run python -m scripts.evaluate live")
    rows = json.loads(p.read_text())["rows"]
    if not 0 <= index < len(rows):
        raise HTTPException(404, "unknown alert")
    return {"off": rows[index]["off"], "on": rows[index]["on"]}


@app.get("/api/results")
def results():
    out = {}
    for k in ("live", "curve"):
        p = ROOT / f"data/results_{k}.json"
        out[k] = json.loads(p.read_text()) if p.exists() else None
    return out
