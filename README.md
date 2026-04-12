---
title: SRE Incident Response Environment
emoji: "\U0001F6E1\uFE0F"
colorFrom: green
colorTo: gray
sdk: docker
pinned: false
app_port: 7860
tags:
  - openenv
---

# SRE Incident Response Simulator

An **OpenEnv-compliant** reinforcement learning environment for training AI agents to diagnose and resolve production incidents — like a real SRE on-call engineer.

## Overview & Motivation

Site Reliability Engineering (SRE) is a critical real-world discipline where engineers must rapidly diagnose and resolve production incidents under time pressure. This environment simulates realistic production incidents in a microservices architecture, providing a challenging testbed for AI agents.

**Why this environment?**
- **Real-world grounding**: Every scenario is based on actual production incidents that SREs face daily
- **Multi-step reasoning**: Agents must correlate evidence across services, form hypotheses, and test them
- **Tool use**: 11 diagnostic and remediation tools mirror real SRE workflows
- **Incremental rewards**: Partial credit for investigation progress, not just final resolution
- **Multiple trajectories**: Different diagnostic paths lead to different scores

## Action Space

Each action calls one of 11 tools with parameters:

| Tool | Parameters | Description |
|------|-----------|-------------|
| `query_logs` | service, filter (ERROR/WARN/INFO) | Query service logs |
| `check_metrics` | service, metric (cpu/memory/latency/error_rate/connections/all) | Check service metrics |
| `describe_service` | service | Get service config and dependencies |
| `check_deployments` | service (optional) | Check recent deployments |
| `analyze_memory` | service | Deep memory analysis |
| `run_diagnostic` | service, check (health/connectivity/resources) | Run diagnostic checks |
| `restart_service` | service | Restart a service |
| `rollback_deploy` | service | Rollback last deployment |
| `scale_service` | service, replicas | Scale service replicas |
| `write_postmortem` | summary, root_cause | File incident postmortem |
| `escalate` | reason | Escalate to on-call team |

## Observation Space

Each observation includes:
- **alerts**: Active PagerDuty-style alerts with severity, service, message
- **services**: Health map of all 6 services (status, CPU, memory, error rate, latency)
- **tool_output**: Text output from the last tool call
- **insights_discovered**: Key findings the agent has uncovered
- **reward**: Incremental reward for the current step
- **cumulative_reward**: Total score (0.0 to 1.0)
- **available_tools**: List of all available tools
- **step_count** / **max_steps**: Progress tracking

## Tasks

### Task 1: API Server Outage (Easy)
- **Scenario**: Bad config deployed to api-gateway with invalid DB connection string
- **Services**: 3 (api-gateway, auth-service, user-db)
- **Expected steps**: 5-10 | **Max steps**: 20
- **Solution**: Check logs -> Find bad deploy -> Rollback
- **Key challenge**: Straightforward investigation and fix

### Task 2: Cascading Database Failure (Medium)
- **Scenario**: Worker-queue long query exhausts user-db connection pool, cascading to auth-service and api-gateway
- **Services**: 5 (api-gateway, auth-service, user-db, cache-service, worker-queue)
- **Expected steps**: 10-20 | **Max steps**: 30
- **Solution**: Correlate across services -> Identify DB pool exhaustion -> Fix root cause
- **Key challenge**: Multiple services affected; must identify ROOT cause, not symptoms

### Task 3: Memory Leak Under Traffic Spike (Hard)
- **Scenario**: ml-service has gradual memory leak from 2-day-old deploy. Traffic spike (marketing campaign) is a RED HERRING that accelerated OOM.
- **Services**: All 6 services
- **Expected steps**: 15-30 | **Max steps**: 40
- **Solution**: Distinguish spike from leak -> Analyze memory -> Rollback ml-service -> Write postmortem
- **Key challenge**: Must identify the traffic spike as NOT the root cause; requires memory analysis

## Reward Function

Rewards are **incremental** throughout the episode:

| Category | Reward Range | Examples |
|----------|-------------|---------|
| Key insight discovery | +0.05 to +0.15 | Finding root cause in logs, identifying cascade chain |
| Correct remediation | +0.10 to +0.40 | Rolling back bad deploy, scaling bottleneck service |
| Wrong action penalty | -0.02 to -0.05 | Restarting unaffected service, unknown tool |
| Repeated action penalty | -0.05 | Same tool+params within last 3 actions (loop detection) |
| Destructive on healthy | -0.03 | Restarting/rolling back a healthy service |
| Postmortem bonus | +0.10 | Filing comprehensive postmortem (Task 3) |

## Setup & Usage

### Install dependencies
```bash
pip install -r requirements.txt
```

### Run locally
```bash
uvicorn server.app:app --host 0.0.0.0 --port 7860
```

### Docker
```bash
docker build -t sre-incident-response .
docker run -p 7860:7860 sre-incident-response
```

### Deploy to HuggingFace Spaces
```bash
openenv push --repo-id YOUR_USERNAME/sre-incident-response
```

### Python usage
```python
import requests

# Reset with a task
resp = requests.post("http://localhost:7860/reset", json={"task_id": "task_1"})
obs = resp.json()["observation"]

# Take an action
resp = requests.post("http://localhost:7860/step", json={
    "tool": "query_logs",
    "params": {"service": "api-gateway", "filter": "ERROR"}
})
result = resp.json()
print(result["observation"]["tool_output"])
print(f"Reward: {result['reward']}")
```

## Baseline Inference

```bash
export ENV_URL="http://localhost:7860"
export HF_TOKEN="your-token"  # or OPENAI_API_KEY
python inference.py
```

### Baseline Scores (GPT-4o)

| Task | Difficulty | Score | Steps |
|------|-----------|-------|-------|
| Task 1 | Easy | 0.800 | 5 |
| Task 2 | Medium | 0.650 | 6 |
| Task 3 | Hard | 0.850 | 7 |
| **Average** | - | **0.767** | - |

## Architecture

```
sre_incident_response/
├── models.py           # Pydantic: Action, Observation, State (OpenEnv base classes)
├── client.py           # HTTPEnvClient for remote connection
├── openenv.yaml        # OpenEnv manifest
├── pyproject.toml      # Dependencies
├── inference.py        # Baseline inference script (uses OpenAI client)
├── Dockerfile          # HF Spaces compatible (port 7860)
├── requirements.txt    # Python deps
├── README.md           # This file
└── server/
    ├── app.py          # Uses create_fastapi_app() for OpenEnv compliance
    ├── environment.py  # Environment(openenv.core) with reset/step/state
    └── tasks/
        └── __init__.py # Task definitions (3 scenarios)
```

## License

BSD-3-Clause
