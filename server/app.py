"""FastAPI server for SRE Incident Response Environment."""
try:
    from openenv.core.env_server import create_fastapi_app
    from .environment import SREEnvironment
    try:
        from ..models import SREAction, SREObservation
    except ImportError:
        from models import SREAction, SREObservation
except ImportError:
    from openenv.core.env_server import create_fastapi_app
    from environment import SREEnvironment
    from models import SREAction, SREObservation

app = create_fastapi_app(SREEnvironment, SREAction, SREObservation)