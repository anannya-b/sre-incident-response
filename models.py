"""Type-safe models for SRE Incident Response Environment.
Uses OpenEnv base classes for full spec compliance.

NOTE: These are Pydantic models (no @dataclass) because the OpenEnv
base classes Action, Observation, State all inherit from pydantic.BaseModel.
Mixing stdlib @dataclass with Pydantic BaseModel causes __pydantic_extra__ errors.
"""
from typing import List, Dict, Any, Optional, Union
from pydantic import Field

from openenv.core.env_server import Action, Observation, State


class SREAction(Action):
    """An action the agent can take: calling a diagnostic/remediation tool."""
    tool: str = Field(default="")
    params: Dict[str, Any] = Field(default_factory=dict)


class SREObservation(Observation):
    """What the agent observes after each step."""
    # done and reward are already defined on Observation base class
    alerts: List[Dict[str, str]] = Field(default_factory=list)
    services: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    tool_output: str = Field(default="")
    message: str = Field(default="")
    cumulative_reward: float = Field(default=0.0)
    step_count: int = Field(default=0)
    max_steps: int = Field(default=0)
    available_tools: List[str] = Field(default_factory=list)
    insights_discovered: List[str] = Field(default_factory=list)


class SREState(State):
    """Episode state tracking."""
    # episode_id and step_count are already on State base class
    task_id: str = Field(default="")
    cumulative_reward: float = Field(default=0.0)
    done: bool = Field(default=False)
    insights_discovered: List[str] = Field(default_factory=list)
    actions_taken: List[Dict[str, Any]] = Field(default_factory=list)
