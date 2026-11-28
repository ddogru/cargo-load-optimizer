"""cargo_loading: vehicle assignment and 3D load planning for a fixed delivery route.

The core package is interface-independent: the demo app and the API only call
into it, so every algorithm can also be used directly from Python.
"""

from .generator import DEFAULT_FLEET, SIZE_CLASSES, generate_instance
from .models import Cargo, CargoKind, Instance, Vehicle

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_FLEET",
    "SIZE_CLASSES",
    "Cargo",
    "CargoKind",
    "Instance",
    "Vehicle",
    "generate_instance",
]
