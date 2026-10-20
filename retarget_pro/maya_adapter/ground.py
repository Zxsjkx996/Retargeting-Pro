"""Sample Maya ground references and convert them to pure core data."""

from __future__ import annotations

import math
from dataclasses import dataclass

import maya.cmds as cmds

from retarget_pro.core.grounding import GroundReference
from retarget_pro.core.types import Diagnostic


@dataclass(frozen=True)
class GroundReferenceSample:
    """Maya sampling result; ``None`` reference means use automatic foot height."""

    reference: GroundReference | None
    diagnostics: tuple[Diagnostic, ...] = ()


def _warning(code: str, message: str, details: dict[str, object] | None = None) -> Diagnostic:
    return Diagnostic.warning(code, message, details or {})


def sample_ground_reference(
    node_name: str | None,
    *,
    source_kind: str = "object",
) -> GroundReferenceSample:
    """Sample the lowest world-space bound of a Maya plane or reference object.

    The adapter never converts units: Maya returns values in the active scene unit and the core
    receives that height unchanged. Invalid or deleted nodes return a warning so callers can
    fall back to V1 automatic foot-height detection.
    """
    if node_name is None or not str(node_name).strip():
        return GroundReferenceSample(reference=None)
    if source_kind not in {"plane", "object"}:
        raise ValueError("source_kind must be plane or object")
    matches = cmds.ls(str(node_name), long=True) or []
    if len(matches) != 1:
        return GroundReferenceSample(
            reference=None,
            diagnostics=(
                _warning(
                    "GROUND_REFERENCE_INVALID",
                    "The selected ground reference is missing or ambiguous; automatic height will be used.",
                    {"node_name": str(node_name), "matches": sorted(matches)},
                ),
            ),
        )
    resolved = str(matches[0])
    try:
        bounds = tuple(float(value) for value in cmds.exactWorldBoundingBox(resolved))
    except (RuntimeError, TypeError, ValueError) as exc:
        return GroundReferenceSample(
            reference=None,
            diagnostics=(
                _warning(
                    "GROUND_REFERENCE_INVALID",
                    "The selected ground reference has no readable world-space bounds; automatic height will be used.",
                    {"node_name": resolved, "reason": str(exc)},
                ),
            ),
        )
    if len(bounds) != 6 or not all(math.isfinite(value) for value in bounds):
        return GroundReferenceSample(
            reference=None,
            diagnostics=(
                _warning(
                    "GROUND_REFERENCE_INVALID",
                    "The selected ground reference returned invalid world-space bounds; automatic height will be used.",
                    {"node_name": resolved},
                ),
            ),
        )
    return GroundReferenceSample(
        reference=GroundReference(
            height=bounds[1],
            source="maya_plane" if source_kind == "plane" else "maya_object",
            node=resolved,
        )
    )
