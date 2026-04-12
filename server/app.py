"""FastAPI server for SRE Incident Response Environment.
Uses OpenEnv's create_fastapi_app for full spec compliance.
"""
from openenv.core.env_server import create_fastapi_app

from .environment import SREEnvironment
try:
    from ..models import SREAction, SREObservation
except ImportError:
    from models import SREAction, SREObservation

# Pass SREEnvironment as a factory (class, not instance),
# plus action_cls and observation_cls so the step endpoint
# correctly deserializes SREAction (not the base Action class).
app = create_fastapi_app(SREEnvironment, SREAction, SREObservation)