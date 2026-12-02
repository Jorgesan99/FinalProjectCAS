"""Phase 11 - deliverables: exploratory analysis with the generation cost, dashboard view, report and memoria,
presentation, package and gate (built on the Phase 10 modules)."""
from __future__ import annotations

from src.runner import Context, Step, StepPartial


def _pending(ctx: Context) -> dict:
    raise StepPartial()


def steps(after: str) -> list[Step]:
    return [Step("deliverables", run=_pending, after=[after])]
