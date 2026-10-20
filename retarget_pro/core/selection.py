"""Pure source/target skeleton recommendation and selection refresh rules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .types import SkeletonSnapshot


@dataclass(frozen=True)
class SkeletonSelection:
    """Deterministic candidate lists and current source/target selections."""

    source_root: str | None
    target_root: str | None
    source_options: tuple[str, ...]
    target_options: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(set(self.source_options)) != len(self.source_options):
            raise ValueError("source_options must be unique")
        if len(set(self.target_options)) != len(self.target_options):
            raise ValueError("target_options must be unique")
        if self.source_root is not None and self.source_root not in self.source_options:
            raise ValueError("source_root must be present in source_options")
        if self.target_root is not None and self.target_root not in self.target_options:
            raise ValueError("target_root must be present in target_options")
        if self.source_root is not None and self.source_root == self.target_root:
            raise ValueError("source_root and target_root must be different")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible selection state."""
        return {
            "source_root": self.source_root,
            "target_root": self.target_root,
            "source_options": list(self.source_options),
            "target_options": list(self.target_options),
        }


def _validate_snapshots(snapshots: Sequence[SkeletonSnapshot]) -> tuple[SkeletonSnapshot, ...]:
    values = tuple(snapshots)
    if any(not isinstance(snapshot, SkeletonSnapshot) for snapshot in values):
        raise TypeError("snapshots must contain SkeletonSnapshot values")
    roots = [snapshot.root_name for snapshot in values]
    if len(roots) != len(set(roots)):
        raise ValueError("skeleton root names must be unique")
    return values


def _required_validity(
    snapshots: Sequence[SkeletonSnapshot],
    required_valid: Mapping[str, bool] | None,
) -> dict[str, bool]:
    if required_valid is None:
        return {snapshot.root_name: True for snapshot in snapshots}
    return {
        snapshot.root_name: bool(required_valid.get(snapshot.root_name, False))
        for snapshot in snapshots
    }


def recommend_skeletons(
    snapshots: Sequence[SkeletonSnapshot],
    required_valid: Mapping[str, bool] | None = None,
) -> SkeletonSelection:
    """Rank source and target candidates without mutating user selections.

    Sources prefer animated skeletons and then larger animated coverage. Targets prefer
    required-valid skeletons, then unanimated skeletons, with root names breaking ties.
    """
    values = _validate_snapshots(snapshots)
    validity = _required_validity(values, required_valid)
    source_order = tuple(
        sorted(
            values,
            key=lambda snapshot: (
                not snapshot.has_animation,
                -sum(joint.has_animation for joint in snapshot.joints),
                snapshot.root_name,
            ),
        )
    )
    target_order = tuple(
        sorted(
            values,
            key=lambda snapshot: (
                not validity[snapshot.root_name],
                snapshot.has_animation,
                sum(joint.has_animation for joint in snapshot.joints),
                snapshot.root_name,
            ),
        )
    )
    source_options = tuple(snapshot.root_name for snapshot in source_order)
    target_options = tuple(snapshot.root_name for snapshot in target_order)
    source_root = source_options[0] if source_options else None
    target_root = next(
        (root for root in target_options if root != source_root),
        None,
    )
    if target_root is None and source_root is None and target_options:
        target_root = target_options[0]
    return SkeletonSelection(source_root, target_root, source_options, target_options)


def refresh_skeleton_selection(
    snapshots: Sequence[SkeletonSnapshot],
    previous: SkeletonSelection | None = None,
    required_valid: Mapping[str, bool] | None = None,
) -> SkeletonSelection:
    """Refresh candidates while preserving still-available user selections."""
    recommendation = recommend_skeletons(snapshots, required_valid)
    if previous is None:
        return recommendation
    available = set(recommendation.source_options)
    source_root = previous.source_root if previous.source_root in available else None
    target_root = previous.target_root if previous.target_root in available else None
    if source_root is None:
        source_root = recommendation.source_root
    if target_root == source_root:
        target_root = None
    if target_root is None:
        target_root = next(
            (root for root in recommendation.target_options if root != source_root),
            None,
        )
    return SkeletonSelection(
        source_root,
        target_root,
        recommendation.source_options,
        recommendation.target_options,
    )
