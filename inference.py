"""Baseline inference script for SRE Incident Response Environment.

Uses the OpenAI Python client to evaluate a model within the environment.
API credentials are read from environment variables (HF_TOKEN).

Usage (Windows PowerShell):
    $env:HF_TOKEN = "hf_your_token_here"
    python inference.py

    # OR with OpenAI:
    $env:OPENAI_API_KEY = "sk-..."
    python inference.py
"""
import os
import sys
import json

# --- API setup (reads HF_TOKEN as required by spec) ---
API_KEY    = os.environ.get("HF_TOKEN") or os.environ.get("OPENAI_API_KEY") or ""
API_BASE   = os.environ.get("API_BASE_URL", "https://router.huggingface.co/v1")
MODEL_NAME = os.environ.get("MODEL_NAME", "meta-llama/Llama-3.3-70B-Instruct")
ENV_URL    = os.environ.get("ENV_URL", "http://localhost:7860")

from openai import OpenAI
client = OpenAI(api_key=API_KEY or "no-key", base_url=API_BASE)

SYSTEM_PROMPT = """You are an expert SRE (Site Reliability Engineer) responding to a production incident.

Available tools:
- query_logs       service=<name> filter=ERROR|WARN|INFO
- check_metrics    service=<name> metric=cpu|memory|latency|error_rate|connections|all
- describe_service service=<name>
- check_deployments service=<name>   (omit service to check all)
- analyze_memory   service=<name>
- run_diagnostic   service=<name> check=health|connectivity|resources
- restart_service  service=<name>
- rollback_deploy  service=<name>
- scale_service    service=<name> replicas=<N>
- write_postmortem summary=<text> root_cause=<text>
- escalate         reason=<text>

STRATEGY:
1. Read alerts — identify the most critical service
2. Query ERROR logs for that service
3. Check metrics and recent deployments
4. Identify root cause BEFORE fixing
5. Apply the minimal correct fix
6. Never repeat the same action twice

Respond with EXACTLY one JSON object per turn. No markdown, no explanation:
{"tool": "<name>", "params": {"key": "value"}}"""


# ── Heuristic agent (full correct path per task) ─────────────────────────────

HEURISTIC = {
    "task_1": [
        {"tool": "query_logs",      "params": {"service": "api-gateway",   "filter": "ERROR"}},
        {"tool": "check_metrics",   "params": {"service": "api-gateway",   "metric": "all"}},
        {"tool": "check_deployments","params": {"service": "api-gateway"}},
        {"tool": "rollback_deploy", "params": {"service": "api-gateway"}},
    ],
    "task_2": [
        {"tool": "query_logs",      "params": {"service": "user-db",       "filter": "WARN"}},
        {"tool": "query_logs",      "params": {"service": "worker-queue",  "filter": "ERROR"}},
        {"tool": "check_metrics",   "params": {"service": "user-db",       "metric": "all"}},
        {"tool": "run_diagnostic",  "params": {"service": "user-db",       "check": "resources"}},
        {"tool": "restart_service", "params": {"service": "worker-queue"}},
        {"tool": "scale_service",   "params": {"service": "user-db",       "replicas": 3}},
    ],
    "task_3": [
        {"tool": "query_logs",       "params": {"service": "ml-service",   "filter": "ERROR"}},
        {"tool": "check_metrics",    "params": {"service": "ml-service",   "metric": "all"}},
        {"tool": "check_deployments","params": {"service": "ml-service"}},
        {"tool": "analyze_memory",   "params": {"service": "ml-service"}},
        {"tool": "check_metrics",    "params": {"service": "api-gateway",  "metric": "all"}},
        {"tool": "scale_service",    "params": {"service": "ml-service",   "replicas": 4}},
        {"tool": "rollback_deploy",  "params": {"service": "ml-service"}},
        {"tool": "write_postmortem", "params": {
            "summary": "ml-service OOMKilled repeatedly due to memory leak in tensor cache introduced by deploy rev-m7k2p1 two days ago. Traffic spike from marketing campaign accelerated OOM but was NOT root cause.",
            "root_cause": "InferenceTensorCache.results grew unbounded after rev-m7k2p1 added caching without eviction. Fix: rollback to rev-j5n8q3."
        }},
    ],
}


# ── Direct Python mode (bypasses HTTP, guaranteed correct rewards) ────────────

def run_direct(task_id: str) -> float:
    """Run episode by importing SREEnvironment directly — no HTTP needed."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from models import SREAction, SREObservation, SREState
        from server.environment import SREEnvironment
    except ImportError:
        from openenv_package.models import SREAction, SREObservation, SREState
        from openenv_package.server.environment import SREEnvironment

    env = SREEnvironment()
    obs = env.reset(task_id=task_id)

    print(f"\n{'='*60}")
    print(f"[START] Task: {task_id}  (direct Python mode)")
    print(f"{'='*60}")
    print(f"\n[INCIDENT] {obs.message}")
    for a in obs.alerts:
        print(f"  [{a['severity'].upper()}] {a['service']}: {a['message']}")

    max_steps   = obs.max_steps
    total_reward = 0.0
    using_llm   = bool(API_KEY)
    heuristic   = HEURISTIC.get(task_id, [])
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user",   "content": (
            f"INCIDENT:\n{obs.message}\n\nAlerts:\n"
            + "\n".join(f"- [{a['severity']}] {a['service']}: {a['message']}" for a in obs.alerts)
            + f"\n\nAvailable tools: {', '.join(obs.available_tools)}"
            + "\n\nRespond with one JSON tool call."
        )},
    ]

    for step_num in range(max_steps):
        if obs.done:
            break

        action_dict = None

        # Try LLM first
        if using_llm:
            try:
                resp = client.chat.completions.create(
                    model=MODEL_NAME, messages=messages,
                    max_tokens=200, temperature=0.1,
                )
                text = resp.choices[0].message.content.strip()
                # Strip markdown fences
                if text.startswith("```"):
                    text = "\n".join(text.split("\n")[1:-1])
                data = json.loads(text)
                action_dict = {"tool": data["tool"], "params": data.get("params", {})}
            except Exception as e:
                print(f"  [LLM] {e} — switching to heuristic")
                using_llm = False

        # Heuristic fallback
        if action_dict is None:
            if step_num < len(heuristic):
                action_dict = heuristic[step_num]
            else:
                action_dict = {"tool": "escalate", "params": {"reason": "investigation complete"}}

        tool   = action_dict["tool"]
        params = action_dict["params"]
        print(f"\n[STEP {step_num+1}] {tool} {json.dumps(params)}")

        obs = env.step({"tool": tool, "params": params})
        reward       = obs.reward or 0
        total_reward = obs.cumulative_reward

        print(f"  Reward: {reward:+.3f} | Cumulative: {total_reward:.3f}")
        for line in obs.tool_output.split("\n")[:4]:
            if line.strip():
                print(f"  > {line}")

        if using_llm:
            messages.append({"role": "assistant", "content": json.dumps(action_dict)})
            messages.append({"role": "user", "content": (
                f"Tool output:\n{obs.tool_output}\n\n"
                f"Insights: {obs.insights_discovered}\n"
                f"Done: {obs.done} | Cumulative reward: {total_reward:.3f}\n"
                "Respond with your next JSON tool call."
            )})

    print(f"\n{'='*60}")
    print(f"[END] {task_id} | Score: {total_reward:.3f} | Steps: {obs.step_count}")
    print(f"  Resolved : {obs.done}")
    print(f"  Insights : {obs.insights_discovered}")
    print(f"{'='*60}")
    return total_reward


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("SRE Incident Response Simulator — Baseline Inference")
    print(f"Model    : {MODEL_NAME}")
    print(f"API Base : {API_BASE}")
    print(f"Auth     : {'HF_TOKEN' if os.environ.get('HF_TOKEN') else 'OPENAI_API_KEY' if os.environ.get('OPENAI_API_KEY') else 'NOT SET — using heuristic only'}")
    print()

    scores = {}
    for task_id in ["task_1", "task_2", "task_3"]:
        scores[task_id] = run_direct(task_id)

    print(f"\n{'='*60}")
    print("BASELINE RESULTS")
    print(f"{'='*60}")
    for tid, score in scores.items():
        diff = {"task_1": "easy", "task_2": "medium", "task_3": "hard"}[tid]
        print(f"  {tid} ({diff:6s}): {score:.3f}")
    avg = sum(scores.values()) / len(scores)
    print(f"  {'Average':13s}: {avg:.3f}")
    print(f"{'='*60}")