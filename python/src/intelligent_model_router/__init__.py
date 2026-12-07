"""Intelligent Model Router: pick a model for each prompt by its type and complexity.

from intelligent_model_router import Router

router = Router()
route = router.route("fix the navbar overlap")
print(route.model, route.reason)
"""

from intelligent_model_router.config import ConfigError, LoadedConfig, load_config
from intelligent_model_router.engine import Score
from intelligent_model_router.log import DecisionLog
from intelligent_model_router.policy import Decision, Policy, Step
from intelligent_model_router.router import Route, Router
from intelligent_model_router.session import Session, Workload, is_followup

__all__ = [
    "ConfigError",
    "Decision",
    "DecisionLog",
    "LoadedConfig",
    "Policy",
    "Route",
    "Router",
    "Score",
    "Session",
    "Step",
    "Workload",
    "is_followup",
    "load_config",
]
__version__ = "0.1.0"
