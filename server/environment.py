"""SRE Incident Response Environment - Core Logic.

Implements the OpenEnv Environment interface with reset(), step(), state.
Inherits from openenv.core.env_server.Environment for full spec compliance.
"""
import uuid
from typing import Optional

from openenv.core.env_server import Environment

try:
    from models import SREAction, SREObservation, SREState          # running from inside openenv_package/
except ImportError:
    from openenv_package.models import SREAction, SREObservation, SREState  # running from project root
from .tasks import TASKS, AVAILABLE_TOOLS, build_services_base


class SREEnvironment(Environment):
    """SRE Incident Response Environment.

    Simulates production incidents that an AI agent must diagnose and resolve.
    3 tasks spanning easy -> medium -> hard difficulty.

    Implements the OpenEnv Environment interface:
    - reset() -> SREObservation (initial observation)
    - step(action) -> SREObservation (observation after action)
    - state -> SREState (episode metadata)
    """

    def __init__(self):
        self._state = SREState()
        self._services = {}
        self._alerts = []
        self._resolved = False
        self._recent_actions = []  # Track for loop detection

    def reset(self, seed=None, episode_id=None, task_id="task_1", **kwargs) -> SREObservation:
        """Reset environment with a specific task. Returns initial observation."""
        if task_id not in TASKS:
            task_id = "task_1"
        task = TASKS[task_id]

        self._state = SREState(
            episode_id=episode_id or str(uuid.uuid4()),
            step_count=0,
            task_id=task_id,
            cumulative_reward=0.0,
            done=False,
            insights_discovered=[],
            actions_taken=[],
        )
        self._services = build_services_base()
        for svc_name, overrides in task.get("initial_overrides", {}).items():
            if svc_name in self._services:
                self._services[svc_name].update(overrides)
        self._alerts = list(task["initial_alerts"])
        self._resolved = False
        self._recent_actions = []

        return SREObservation(
            done=False,
            reward=None,
            alerts=self._alerts,
            services=self._clean_services(),
            tool_output="Environment reset. Incident in progress. Investigate and resolve.",
            message=f"INCIDENT: {task['title']} - {task['description']}",
            cumulative_reward=0.0,
            step_count=0,
            max_steps=task["max_steps"],
            available_tools=AVAILABLE_TOOLS,
            insights_discovered=[],
        )

    def step(self, action, timeout_s=None, **kwargs) -> SREObservation:
        """Execute a tool action and return observation with reward."""
        if isinstance(action, SREAction):
            tool = action.tool
            params = action.params
        elif isinstance(action, dict):
            tool = action.get("tool", "")
            params = action.get("params", {})
        else:
            tool = str(action)
            params = {}

        task = TASKS[self._state.task_id]
        self._state.step_count += 1

        # Execute tool and get reward
        output, step_reward, new_insights = self._execute_tool(tool, params, task)

        # Penalize repeated/loop actions (same tool+params within last 3 actions)
        action_sig = f"{tool}:{sorted(params.items())}"
        if action_sig in self._recent_actions[-3:]:
            step_reward -= 0.05  # Loop penalty
            output += "\n[WARNING] Repeated action detected. -0.05 penalty."
        self._recent_actions.append(action_sig)

        # Penalize destructive actions on healthy services
        service = params.get("service", "")
        if tool in ("restart_service", "rollback_deploy", "scale_service"):
            svc = self._services.get(service, {})
            if svc.get("status") == "healthy" and service not in task.get("initial_overrides", {}):
                step_reward -= 0.03  # Penalty for unnecessary destructive action
                output += "\n[WARNING] Action on healthy service. -0.03 penalty."

        # Update insights
        for ins in new_insights:
            if ins not in self._state.insights_discovered:
                self._state.insights_discovered.append(ins)

        # Clamp reward
        self._state.cumulative_reward = round(
            max(0.0, min(self._state.cumulative_reward + step_reward, 1.0)), 4
        )
        self._state.actions_taken.append({
            "step": self._state.step_count,
            "tool": tool,
            "params": params,
            "reward": round(step_reward, 4),
        })

        done = self._resolved or self._state.step_count >= task["max_steps"]
        self._state.done = done

        return SREObservation(
            done=done,
            reward=round(step_reward, 4),
            alerts=self._alerts,
            services=self._clean_services(),
            tool_output=output,
            message=f"Step {self._state.step_count}/{task['max_steps']} | Reward: {step_reward:+.3f}"
                + (" | INCIDENT RESOLVED!" if self._resolved else "")
                + (" | MAX STEPS REACHED" if self._state.step_count >= task["max_steps"] and not self._resolved else ""),
            cumulative_reward=self._state.cumulative_reward,
            step_count=self._state.step_count,
            max_steps=task["max_steps"],
            available_tools=AVAILABLE_TOOLS,
            insights_discovered=list(self._state.insights_discovered),
        )

    @property
    def state(self) -> SREState:
        """Return current episode state."""
        return self._state

    def _clean_services(self):
        return {
            k: {kk: vv for kk, vv in v.items() if kk != "depends_on"}
            for k, v in self._services.items()
        }

    def _execute_tool(self, tool: str, params: dict, task: dict):
        """Execute tool and return (output, reward, insights)."""
        service = params.get("service", "")
        step_reward = 0.0
        insights = []
        output = ""

        if tool == "query_logs":
            log_filter = params.get("filter", "ERROR")
            svc_logs = task.get("log_data", {}).get(service, {})
            if not svc_logs:
                output = f"No logs for '{service}'. Available: {', '.join(task['log_data'].keys())}"
            else:
                entries = svc_logs.get(log_filter, [])
                output = f"=== LOGS [{service}] filter={log_filter} ===\n" + ("\n".join(entries) if entries else "No entries.")
                if service in task.get("initial_overrides", {}) and log_filter == "ERROR":
                    for key, insight in task["key_insights"].items():
                        if any(w in key for w in ["logs", "errors", "oom", "502", "timeout", "kills"]):
                            if key not in self._state.insights_discovered:
                                insights.append(key)
                                step_reward += insight["reward"]

        elif tool == "check_metrics":
            svc_metrics = task.get("metric_data", {}).get(service, {})
            if not svc_metrics:
                output = f"No metrics for '{service}'."
            else:
                metric = params.get("metric", "all")
                if metric == "all":
                    output = f"=== METRICS [{service}] ===\n" + "\n".join(f"  {k}: {v}" for k, v in svc_metrics.items())
                else:
                    output = f"  {metric}: {svc_metrics.get(metric, 'N/A')}"
                for key, insight in task["key_insights"].items():
                    if any(w in key for w in ["metric", "spike", "exhausted", "pool", "memory", "traffic", "legit"]):
                        if service in task.get("initial_overrides", {}) and key not in self._state.insights_discovered:
                            insights.append(key)
                            step_reward += insight["reward"]

        elif tool == "describe_service":
            svc = self._services.get(service, {})
            output = (f"=== SERVICE [{service}] ===\n  Type: {svc.get('type')}\n"
                      f"  Status: {svc.get('status')}\n  Replicas: {svc.get('replicas')}\n"
                      f"  Deps: {', '.join(svc.get('depends_on', []))}") if svc else f"Not found: {service}"

        elif tool == "check_deployments":
            if service:
                output = f"=== DEPLOYMENTS [{service}] ===\n{task.get('deployment_data', {}).get(service, 'N/A')}"
            else:
                output = "=== ALL DEPLOYMENTS ===\n" + "\n".join(
                    f"[{s}] {d}" for s, d in task.get("deployment_data", {}).items())
            for key, insight in task["key_insights"].items():
                if ("deploy" in key or "bad_deploy" in key) and key not in self._state.insights_discovered:
                    insights.append(key)
                    step_reward += insight["reward"]

        elif tool == "analyze_memory":
            mem_data = task.get("memory_analysis", {}).get(service, f"No anomalies for {service}.")
            output = mem_data
            for key, insight in task["key_insights"].items():
                if any(w in key for w in ["leak", "tensor", "memory"]):
                    if key not in self._state.insights_discovered:
                        insights.append(key)
                        step_reward += insight["reward"]

        elif tool == "run_diagnostic":
            svc = self._services.get(service, {})
            check = params.get("check", "health")
            output = (f"=== DIAGNOSTIC [{service}] {check} ===\n  Status: {svc.get('status')}\n"
                      f"  CPU: {svc.get('cpu_usage')}%\n  Memory: {svc.get('memory_usage')}%") if svc else f"Not found: {service}"
            for key, insight in task["key_insights"].items():
                if ("cascade" in key or "understood" in key or "worker" in key or "long_query" in key) and service in task.get("initial_overrides", {}):
                    if key not in self._state.insights_discovered:
                        insights.append(key)
                        step_reward += insight["reward"]

        elif tool == "rollback_deploy":
            action_key = f"rollback_{service.replace('-', '_')}"
            critical = task.get("critical_actions", {}).get(action_key, {})
            if critical:
                if not self._already_rewarded("rollback_deploy", service):
                    step_reward += critical["reward"]
                if critical.get("resolves"):
                    self._services[service]["status"] = "healthy"
                    self._services[service]["error_rate"] = 0.1
                    self._services[service]["memory_usage"] = 55.0
                    self._resolved = True
                    for svc_name, svc_data in self._services.items():
                        if service in svc_data.get("depends_on", []):
                            self._services[svc_name]["status"] = "healthy"
                            self._services[svc_name]["error_rate"] = 0.1
                output = f"=== ROLLBACK [{service}] ===\nRolled back to previous stable version."
            else:
                output = f"No deployment to rollback for {service}."
                step_reward -= 0.02

        elif tool == "restart_service":
            action_key = f"restart_{service.replace('-', '_')}"
            critical = task.get("critical_actions", {}).get(action_key, {})
            if critical:
                if not self._already_rewarded("restart_service", service):
                    step_reward += critical["reward"]
                if critical.get("resolves"):
                    self._services[service]["status"] = "healthy"
                    self._resolved = True
                output = f"=== RESTART [{service}] ===\nService restarted."
            else:
                output = f"Restarted {service}. No significant change."
                step_reward -= 0.02

        elif tool == "scale_service":
            replicas = params.get("replicas", 5)
            action_key = f"scale_{service.replace('-', '_')}"
            critical = task.get("critical_actions", {}).get(action_key, {})
            if service in self._services:
                self._services[service]["replicas"] = replicas
            if critical:
                if not self._already_rewarded("scale_service", service):
                    step_reward += critical["reward"]
                if critical.get("resolves"):
                    self._services[service]["status"] = "healthy"
                    self._resolved = True
            output = f"=== SCALE [{service}] ===\nScaled to {replicas} replicas."

        elif tool == "write_postmortem":
            action_key = "write_postmortem"
            critical = task.get("critical_actions", {}).get(action_key, {})
            existing_tools = [a.get("tool") for a in self._state.actions_taken]
            if critical and "write_postmortem" not in existing_tools:
                step_reward += critical["reward"]
            output = f"=== POSTMORTEM RECORDED ===\nSummary: {params.get('summary', 'N/A')}\nRoot Cause: {params.get('root_cause', 'N/A')}"

        elif tool == "escalate":
            output = f"=== ESCALATION ===\nEscalated: {params.get('reason', 'N/A')}"
            step_reward += 0.02

        else:
            output = f"Unknown tool: {tool}. Available: {', '.join(AVAILABLE_TOOLS)}"
            step_reward -= 0.05

        return output, step_reward, insights
    
    def _already_rewarded(self, tool: str, service: str) -> bool:
        """Check if this (tool, service) combination has already earned a reward."""
        return any(
        a.get("tool") == tool and a.get("params", {}).get("service", "") == service
        for a in self._state.actions_taken
    )