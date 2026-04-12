"""Client for SRE Incident Response Environment.
Uses OpenEnv's HTTPEnvClient for full spec compliance.
"""
from dataclasses import dataclass
from typing import Optional

from openenv.core.http_env_client import HTTPEnvClient
from openenv.core.types import StepResult

from .models import SREAction, SREObservation, SREState


class SREIncidentResponseEnv(EnvClient[SREAction, SREObservation]):
    """Client for connecting to the SRE Incident Response environment.

    Usage (async):
        async with SREIncidentResponseEnv(base_url="http://localhost:7860") as client:
            result = await client.reset()
            result = await client.step(SREAction(tool="query_logs", params={"service": "api-gateway"}))

    Usage (sync):
        with SREIncidentResponseEnv(base_url="http://localhost:7860").sync() as client:
            result = client.reset()
            result = client.step(SREAction(tool="query_logs", params={"service": "api-gateway"}))
    """

    def _step_payload(self, action: SREAction) -> dict:
        """Convert typed action to JSON for HTTP transport."""
        return {
            "tool": action.tool,
            "params": action.params,
        }

    def _parse_result(self, payload: dict) -> StepResult:
        """Parse HTTP JSON response into typed observation."""
        obs_data = payload.get("observation", payload)
        return StepResult(
            observation=SREObservation(
                done=obs_data.get("done", False),
                reward=obs_data.get("reward"),
                alerts=obs_data.get("alerts", []),
                services=obs_data.get("services", {}),
                tool_output=obs_data.get("tool_output", ""),
                message=obs_data.get("message", ""),
                cumulative_reward=obs_data.get("cumulative_reward", 0.0),
                step_count=obs_data.get("step_count", 0),
                max_steps=obs_data.get("max_steps", 0),
                available_tools=obs_data.get("available_tools", []),
                insights_discovered=obs_data.get("insights_discovered", []),
            ),
            reward=payload.get("reward", obs_data.get("reward", 0.0)),
            done=payload.get("done", obs_data.get("done", False)),
        )

    def _parse_state(self, payload: dict) -> SREState:
        """Parse state response."""
        return SREState(
            episode_id=payload.get("episode_id"),
            step_count=payload.get("step_count", 0),
            task_id=payload.get("task_id", ""),
            cumulative_reward=payload.get("cumulative_reward", 0.0),
            done=payload.get("done", False),
            insights_discovered=payload.get("insights_discovered", []),
            actions_taken=payload.get("actions_taken", []),
        )
