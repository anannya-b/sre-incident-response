import os
import json
import requests
from openai import OpenAI
from typing import List, Optional

ENV_URL = os.environ.get("ENV_URL", "http://localhost:7860")

API_BASE_URL = os.getenv("API_BASE_URL", "https://api-inference.huggingface.co/v1")
MODEL_NAME = os.getenv("MODEL_NAME", "meta-llama/Llama-3.3-70B-Instruct")
HF_TOKEN = os.getenv("HF_TOKEN")
LOCAL_IMAGE_NAME = os.getenv("LOCAL_IMAGE_NAME")

client = OpenAI(base_url=API_BASE_URL, api_key=HF_TOKEN)

SYSTEM_PROMPT = """You are an expert SRE (Site Reliability Engineer) responding to a production incident.

Available tools:
- query_logs <service> [filter=ERROR|WARN|INFO]
- check_metrics <service> [metric=cpu|memory|latency|error_rate|connections|all]
- describe_service <service>
- check_deployments [service]
- analyze_memory <service>
- run_diagnostic <service> [check=health|connectivity|resources]
- restart_service <service>
- rollback_deploy <service>
- scale_service <service> replicas=<N>
- write_postmortem summary=<text> root_cause=<text>
- escalate reason=<text>

STRATEGY:
1. Read the alerts carefully
2. Query logs and metrics for affected services
3. Check recent deployments
4. Identify root cause BEFORE taking remediation action
5. Apply the minimal fix that resolves the root cause
6. Do NOT repeat the same action twice

Respond with EXACTLY one tool call per turn in this JSON format:
{"tool": "<tool_name>", "params": {"key": "value"}}
"""


def log_start(task: str, env: str, model: str) -> None:
    print(f"[START] task={task} env={env} model={model}", flush=True)


def log_step(step: int, action: str, reward: float, done: bool, error: Optional[str]) -> None:
    error_val = error if error else "null"
    print(f"[STEP] step={step} action={action} reward={reward:.2f} done={str(done).lower()} error={error_val}", flush=True)


def log_end(success: bool, steps: int, score: float, rewards: List[float]) -> None:
    rewards_str = ",".join(f"{r:.2f}" for r in rewards)
    print(f"[END] success={str(success).lower()} steps={steps} score={score:.3f} rewards={rewards_str}", flush=True)


def parse_llm_response(text):
    try:
        data = json.loads(text.strip())
        return data.get("tool", ""), data.get("params", {})
    except json.JSONDecodeError:
        pass
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
                return data.get("tool", ""), data.get("params", {})
            except json.JSONDecodeError:
                continue
    return "", {}


def generate_heuristic_action(obs, step_num):
    alerts = obs.get("alerts", [])
    critical = [a["service"] for a in alerts if a.get("severity") == "critical"]
    actions = [
        (0, lambda: f'{{"tool":"query_logs","params":{{"service":"{critical[0]}","filter":"ERROR"}}}}' if critical else '{"tool":"query_logs","params":{"service":"api-gateway","filter":"ERROR"}}'),
        (1, lambda: f'{{"tool":"check_metrics","params":{{"service":"{critical[0]}","metric":"all"}}}}' if critical else '{"tool":"check_metrics","params":{"service":"api-gateway"}}'),
        (2, lambda: '{"tool":"check_deployments","params":{}}'),
        (3, lambda: f'{{"tool":"rollback_deploy","params":{{"service":"{critical[0]}"}}}}' if critical else '{"tool":"escalate","params":{"reason":"need assistance"}}'),
    ]
    for threshold, action_fn in actions:
        if step_num == threshold:
            return action_fn()
    return '{"tool":"escalate","params":{"reason":"need assistance"}}'


def run_episode(task_id="task_1"):
    rewards: List[float] = []
    steps_taken = 0
    score = 0.0
    success = False

    log_start(task=task_id, env="sre-incident-response", model=MODEL_NAME)

    try:
        resp = requests.post(f"{ENV_URL}/reset", json={"task_id": task_id})
        data = resp.json()
        obs = data.get("observation", data)

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": (
                f"INCIDENT ALERT:\n{obs['message']}\n\nAlerts:\n"
                + "\n".join(f"- [{a['severity']}] {a['service']}: {a['message']}" for a in obs.get("alerts", []))
                + f"\n\nAvailable tools: {', '.join(obs.get('available_tools', []))}"
                + "\n\nRespond with a JSON tool call."
            )},
        ]

        max_steps = obs.get("max_steps", 20)

        for step_num in range(1, max_steps + 1):
            if obs.get("done"):
                break

            try:
                response = client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=messages,
                    max_tokens=200,
                    temperature=0.1,
                )
                assistant_msg = response.choices[0].message.content
            except Exception as e:
                assistant_msg = generate_heuristic_action(obs, step_num - 1)

            tool, params = parse_llm_response(assistant_msg)
            action_str = json.dumps({"tool": tool, "params": params})

            if not tool:
                log_step(step=step_num, action="null", reward=0.00, done=False, error="parse_failed")
                continue

            step_resp = requests.post(f"{ENV_URL}/step", json={"tool": tool, "params": params})
            step_data = step_resp.json()
            obs = step_data.get("observation", step_data)
            reward = float(step_data.get("reward", obs.get("reward", 0)))
            done = bool(obs.get("done", False))
            error = obs.get("error", None)

            rewards.append(reward)
            steps_taken = step_num

            log_step(step=step_num, action=action_str, reward=reward, done=done, error=error)

            messages.append({"role": "assistant", "content": assistant_msg})
            messages.append({"role": "user", "content": (
                f"Tool output:\n{obs.get('tool_output', '')}\n\n"
                f"Insights discovered: {obs.get('insights_discovered', [])}\n"
                f"Done: {done}\n"
                "Respond with your next JSON tool call."
            )})

            if done:
                break

        score = obs.get("cumulative_reward", sum(rewards))
        score = min(max(float(score), 0.0), 1.0)
        success = score > 0.0

    finally:
        log_end(success=success, steps=steps_taken, score=score, rewards=rewards)

    return score


if __name__ == "__main__":
    print(f"SRE Incident Response Simulator - Baseline Inference")
    print(f"Environment: {ENV_URL}")
    print(f"Model: {MODEL_NAME}")
    print()

    scores = {}
    for task_id in ["task_1", "task_2", "task_3"]:
        scores[task_id] = run_episode(task_id)

    print(f"\n{'='*60}")
    print("BASELINE RESULTS")
    print(f"{'='*60}")
    for tid, score in scores.items():
        difficulty = {"task_1": "easy", "task_2": "medium", "task_3": "hard"}[tid]
        print(f"  {tid} ({difficulty:6s}): {score:.3f}")
    avg = sum(scores.values()) / len(scores)
    print(f"  {'Average':13s}: {avg:.3f}")
    print(f"{'='*60}")