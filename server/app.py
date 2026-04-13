"""FastAPI server for SRE Incident Response Environment.

Custom routes (not create_fastapi_app) so that a single global environment
instance persists state between /reset and /step calls.
create_fastapi_app creates a new env per request which wipes state.
"""
import uuid
from typing import Any, Dict, Optional

from fastapi import FastAPI
from pydantic import BaseModel

from .environment import SREEnvironment

app = FastAPI(
    title="SRE Incident Response Environment",
    version="1.0.0",
    description="OpenEnv-compliant SRE incident response simulation.",
)

# Single global instance — preserves state between /reset and /step
_env = SREEnvironment()


# ── Request models ────────────────────────────────────────────────────────────

class ResetRequest(BaseModel):
    task_id: str = "task_1"
    seed: Optional[int] = None
    episode_id: Optional[str] = None


class StepRequest(BaseModel):
    tool: str
    params: Dict[str, Any] = {}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _obs_dict(obs) -> dict:
    return {
        "done":                obs.done,
        "reward":              obs.reward,
        "alerts":              obs.alerts,
        "services":            obs.services,
        "tool_output":         obs.tool_output,
        "message":             obs.message,
        "cumulative_reward":   obs.cumulative_reward,
        "step_count":          obs.step_count,
        "max_steps":           obs.max_steps,
        "available_tools":     obs.available_tools,
        "insights_discovered": obs.insights_discovered,
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "environment": "sre-incident-response",
        "version": "1.0.0",
    }


@app.post("/reset")
def reset(req: ResetRequest = None):
    if req is None:
        req = ResetRequest()
    obs = _env.reset(
        task_id=req.task_id,
        episode_id=req.episode_id or str(uuid.uuid4()),
    )
    return {"observation": _obs_dict(obs)}


@app.post("/step")
def step(req: StepRequest):
    obs = _env.step({"tool": req.tool, "params": req.params})
    return {
        "observation": _obs_dict(obs),
        "reward":      obs.reward,
        "done":        obs.done,
    }


@app.get("/state")
def state():
    s = _env.state
    return {
        "episode_id":          s.episode_id,
        "step_count":          s.step_count,
        "task_id":             s.task_id,
        "cumulative_reward":   s.cumulative_reward,
        "done":                s.done,
        "insights_discovered": s.insights_discovered,
        "actions_taken":       s.actions_taken,
    }