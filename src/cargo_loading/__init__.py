"""cargo_loading: vehicle assignment and 3D load planning for a fixed delivery route.

The core package is interface-independent: the demo app and the API only call
into it, so every algorithm can also be used directly from Python.
"""

from .generator import DEFAULT_FLEET, LEVELS, SIZE_CLASSES, generate_instance, generate_level
from .kpi import KPIReport, compute_kpis
from .models import Cargo, CargoKind, Instance, Vehicle
from .objective import ObjectiveConfig, evaluate, load_config
from .solution import LoadedVehicle, Placement, Solution
from .validator import ValidationReport, ViolationCode, validate

__version__ = "1.0.0"

__all__ = [
    "DEFAULT_FLEET",
    "LEVELS",
    "SIZE_CLASSES",
    "Cargo",
    "CargoKind",
    "Instance",
    "KPIReport",
    "LoadedVehicle",
    "ObjectiveConfig",
    "Placement",
    "Solution",
    "ValidationReport",
    "Vehicle",
    "ViolationCode",
    "compute_kpis",
    "evaluate",
    "generate_instance",
    "generate_level",
    "load_config",
    "validate",
]
