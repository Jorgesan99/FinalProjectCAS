"""Phase registry: each phase module exposes `steps()` returning its ordered list of steps."""
from __future__ import annotations

import importlib

IMPLEMENTED = {0: "src.phases.phase00", 1: "src.phases.phase01", 2: "src.phases.phase02", 3: "src.phases.phase03",
               4: "src.phases.phase04",
               5: "src.phases.phase05", 6: "src.phases.phase06", 7: "src.phases.phase07",
               8: "src.phases.phase08", 9: "src.phases.phase09",
               10: "src.phases.phase10", 11: "src.phases.phase11"}


def get_steps(phase: int):
    if phase not in IMPLEMENTED:
        raise NotImplementedError(f"phase {phase} is not implemented yet")
    return importlib.import_module(IMPLEMENTED[phase]).steps()
