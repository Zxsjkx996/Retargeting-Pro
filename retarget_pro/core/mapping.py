"""Pure automatic humanoid joint mapping rules."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .skeleton import OPTIONAL_ROLE_FEATURES, REQUIRED_ROLES
from .types import Diagnostic, JointSpec, MappingEntry, MappingSet, SkeletonSnapshot


_ROLE_ORDER = REQUIRED_ROLES + tuple(
    role for role in OPTIONAL_ROLE_FEATURES if role not in REQUIRED_ROLES
)
_AUXILIARY_SUFFIXES = ("twist", "end", "ik", "pole")
_SEPARATOR_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class MappingResult:
    """Automatic mapping output, including missing roles and explanations."""

    mapping: MappingSet
    role_entries: Mapping[str, tuple[MappingEntry, ...]]
    missing_source_roles: tuple[str, ...]
    missing_target_roles: tuple[str, ...]
    warnings: tuple[Diagnostic, ...] = ()

    @property
    def ok(self) -> bool:
        """Return whether every required role has a source and target candidate."""
        return not self.missing_source_roles and not self.missing_target_roles

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible mapping report."""
        return {
            "mapping": self.mapping.to_dict(),
            "role_entries": {
                role: [entry.to_dict() for entry in entries]
                for role, entries in self.role_entries.items()
            },
            "missing_source_roles": list(self.missing_source_roles),
            "missing_target_roles": list(self.missing_target_roles),
            "warnings": [warning.to_dict() for warning in self.warnings],
            "ok": self.ok,
        }


@dataclass(frozen=True)
class MappingValidationResult:
    """Validation report for a reviewed source-to-target mapping."""

    entries: tuple[MappingEntry, ...]
    mapping: MappingSet | None
    role_entries: Mapping[str, tuple[MappingEntry, ...]]
    missing_source_roles: tuple[str, ...] = ()
    missing_target_roles: tuple[str, ...] = ()
    invalid_source_joints: tuple[str, ...] = ()
    invalid_target_joints: tuple[str, ...] = ()
    duplicate_source_joints: tuple[str, ...] = ()
    duplicate_target_joints: tuple[str, ...] = ()
    role_mismatches: tuple[tuple[str, str, str, str], ...] = ()

    @property
    def ok(self) -> bool:
        """Return whether the reviewed mapping can be consumed by the workflow."""
        return bool(
            self.mapping is not None
            and not self.missing_source_roles
            and not self.missing_target_roles
            and not self.invalid_source_joints
            and not self.invalid_target_joints
            and not self.duplicate_source_joints
            and not self.duplicate_target_joints
            and not self.role_mismatches
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible reviewed mapping report."""
        return {
            "mapping": self.mapping.to_dict() if self.mapping is not None else None,
            "entries": [entry.to_dict() for entry in self.entries],
            "role_entries": {
                role: [entry.to_dict() for entry in entries]
                for role, entries in self.role_entries.items()
            },
            "missing_source_roles": list(self.missing_source_roles),
            "missing_target_roles": list(self.missing_target_roles),
            "invalid_source_joints": list(self.invalid_source_joints),
            "invalid_target_joints": list(self.invalid_target_joints),
            "duplicate_source_joints": list(self.duplicate_source_joints),
            "duplicate_target_joints": list(self.duplicate_target_joints),
            "role_mismatches": [list(item) for item in self.role_mismatches],
            "ok": self.ok,
        }


def normalize_joint_name(name: str) -> str:
    """Return a lowercase, namespace-free, separator-stable joint name."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be a non-empty string")
    leaf = name.rsplit("|", 1)[-1].rsplit(":", 1)[-1]
    normalized = _SEPARATOR_RE.sub("_", leaf.lower()).strip("_")
    if normalized.startswith("left_"):
        normalized = "l_" + normalized[5:]
    elif normalized.startswith("right_"):
        normalized = "r_" + normalized[6:]
    elif normalized.startswith("left") and len(normalized) > 4:
        normalized = "l_" + normalized[4:]
    elif normalized.startswith("right") and len(normalized) > 5:
        normalized = "r_" + normalized[5:]
    if normalized.endswith("_left"):
        normalized = normalized[:-5] + "_l"
    elif normalized.endswith("_right"):
        normalized = normalized[:-6] + "_r"
    return normalized


def is_auxiliary_joint(name: str) -> bool:
    """Return whether a joint ends with a known helper-bone suffix."""
    normalized = normalize_joint_name(name).replace("_", "")
    return any(normalized.endswith(suffix) for suffix in _AUXILIARY_SUFFIXES)


def _compact_name(name: str) -> str:
    return normalize_joint_name(name).replace("_", "")


def classify_joint_role(name: str) -> str | None:
    """Classify one normalized joint name into a canonical humanoid role."""
    if is_auxiliary_joint(name):
        return None
    compact = _compact_name(name)
    if compact in {"hips", "hip", "pelvis", "pelvisroot", "root"}:
        return "hips"
    side = ""
    body = compact
    if compact.startswith("l"):
        side, body = "left", compact[1:]
    elif compact.startswith("r"):
        side, body = "right", compact[1:]
    elif compact.endswith("l"):
        side, body = "left", compact[:-1]
    elif compact.endswith("r"):
        side, body = "right", compact[:-1]
    if body.startswith("spine") or body in {"chest", "torso"}:
        return "spine"
    if not side:
        if body in {"head", "neck"}:
            return "head"
        return None
    prefix = side + "_"
    if body.startswith("upperleg") or body.startswith("thigh") or body.startswith("upleg"):
        return prefix + "upper_leg"
    if body.startswith("lowerleg") or body.startswith("shin") or body.startswith("calf"):
        return prefix + "lower_leg"
    if body.startswith("foot") or body.startswith("ankle"):
        return prefix + "foot"
    if body.startswith("toe") or body.startswith("ball"):
        return prefix + "toe"
    if body.startswith("upperarm") or body.startswith("uparm"):
        return prefix + "upper_arm"
    if body in {"arm", "shoulder"}:
        return prefix + "upper_arm"
    if body.startswith("lowerarm") or body.startswith("forearm"):
        return prefix + "lower_arm"
    if body.startswith("hand") or body.startswith("wrist"):
        return prefix + "hand"
    return None


def _depths(snapshot: SkeletonSnapshot) -> dict[str, int]:
    parents = {joint.name: joint.parent for joint in snapshot.joints}
    depths: dict[str, int] = {}

    def depth(name: str) -> int:
        if name in depths:
            return depths[name]
        parent = parents[name]
        depths[name] = 0 if parent is None else depth(parent) + 1
        return depths[name]

    for joint in snapshot.joints:
        depth(joint.name)
    return depths


def _role_candidates(snapshot: SkeletonSnapshot) -> dict[str, list[JointSpec]]:
    groups: dict[str, list[JointSpec]] = {}
    for joint in snapshot.joints:
        role = classify_joint_role(joint.name)
        if role is not None:
            groups.setdefault(role, []).append(joint)
    return groups


def _candidate_order(snapshot: SkeletonSnapshot, candidates: Sequence[JointSpec]) -> list[JointSpec]:
    depths = _depths(snapshot)
    return sorted(
        candidates,
        key=lambda joint: (-depths[joint.name], -joint.length, normalize_joint_name(joint.name)),
    )


def _spine_order(snapshot: SkeletonSnapshot, candidates: Sequence[JointSpec]) -> list[JointSpec]:
    depths = _depths(snapshot)
    return sorted(
        candidates,
        key=lambda joint: (depths[joint.name], normalize_joint_name(joint.name)),
    )


def _confidence(source: JointSpec, target: JointSpec, role: str, depths: tuple[int, int]) -> float:
    exact_name = _compact_name(source.name) == _compact_name(target.name)
    value = 0.95 if exact_name else 0.8
    if depths[0] == depths[1]:
        value += 0.04
    if source.length > 0.0 and target.length > 0.0:
        ratio = min(source.length, target.length) / max(source.length, target.length)
        value += 0.01 * ratio
    return min(0.99, round(value, 4))


def map_skeletons(
    source: SkeletonSnapshot,
    target: SkeletonSnapshot,
) -> MappingResult:
    """Build a deterministic source-to-target mapping with explainable entries."""
    if not isinstance(source, SkeletonSnapshot) or not isinstance(target, SkeletonSnapshot):
        raise TypeError("source and target must be SkeletonSnapshot values")
    source_groups = _role_candidates(source)
    target_groups = _role_candidates(target)
    source_depths = _depths(source)
    target_depths = _depths(target)
    role_entries: dict[str, tuple[MappingEntry, ...]] = {}
    all_entries: list[MappingEntry] = []
    missing_source: list[str] = []
    missing_target: list[str] = []

    for role in _ROLE_ORDER:
        source_candidates = source_groups.get(role, [])
        target_candidates = target_groups.get(role, [])
        if not source_candidates and role in REQUIRED_ROLES:
            missing_source.append(role)
        if not target_candidates and role in REQUIRED_ROLES:
            missing_target.append(role)
        if role == "spine":
            source_candidates = _spine_order(source, source_candidates)
            target_candidates = _spine_order(target, target_candidates)
        else:
            source_candidates = _candidate_order(source, source_candidates)
            target_candidates = _candidate_order(target, target_candidates)
        entries: list[MappingEntry] = []
        for source_joint, target_joint in zip(source_candidates, target_candidates):
            source_depth = source_depths[source_joint.name]
            target_depth = target_depths[target_joint.name]
            reason = (
                "role={} source_candidates={} target_candidates={} "
                "depth={}/{} length={:.4g}/{:.4g} auxiliary_excluded=true"
            ).format(
                role,
                len(source_candidates),
                len(target_candidates),
                source_depth,
                target_depth,
                source_joint.length,
                target_joint.length,
            )
            entry = MappingEntry(
                source_joint=source_joint.name,
                target_joint=target_joint.name,
                confidence=_confidence(
                    source_joint,
                    target_joint,
                    role,
                    (source_depth, target_depth),
                ),
                reason=reason,
            )
            entries.append(entry)
            all_entries.append(entry)
        role_entries[role] = tuple(entries)

    warnings: list[Diagnostic] = []
    for role in sorted(set(missing_source + missing_target)):
        warnings.append(
            Diagnostic.warning(
                "ROLE_MAPPING_MISSING",
                "Automatic mapping could not find both sides of a humanoid role.",
                {
                    "role": role,
                    "source_missing": role in missing_source,
                    "target_missing": role in missing_target,
                },
            )
        )
    return MappingResult(
        mapping=MappingSet(entries=tuple(all_entries)),
        role_entries=role_entries,
        missing_source_roles=tuple(missing_source),
        missing_target_roles=tuple(missing_target),
        warnings=tuple(warnings),
    )


def validate_mapping_override(
    source: SkeletonSnapshot,
    target: SkeletonSnapshot,
    entries: MappingSet | Sequence[MappingEntry],
) -> MappingValidationResult:
    """Validate a reviewed mapping against two snapshots without Maya state.

    ``entries`` accepts a sequence so callers can report duplicate targets before
    ``MappingSet`` construction rejects them.  The returned role grouping is the
    authoritative grouping for downstream role-dependent processing.
    """
    if not isinstance(source, SkeletonSnapshot) or not isinstance(target, SkeletonSnapshot):
        raise TypeError("source and target must be SkeletonSnapshot values")
    if isinstance(entries, MappingSet):
        normalized_entries = tuple(entries.entries)
    else:
        normalized_entries = tuple(entries)
    if any(not isinstance(entry, MappingEntry) for entry in normalized_entries):
        raise TypeError("entries must contain MappingEntry values")

    source_names = {joint.name for joint in source.joints}
    target_names = {joint.name for joint in target.joints}
    source_counts: dict[str, int] = {}
    target_counts: dict[str, int] = {}
    role_entries: dict[str, list[MappingEntry]] = {role: [] for role in _ROLE_ORDER}
    invalid_source: set[str] = set()
    invalid_target: set[str] = set()
    mismatches: list[tuple[str, str, str, str]] = []

    for entry in normalized_entries:
        source_counts[entry.source_joint] = source_counts.get(entry.source_joint, 0) + 1
        target_counts[entry.target_joint] = target_counts.get(entry.target_joint, 0) + 1
        if entry.source_joint not in source_names:
            invalid_source.add(entry.source_joint)
        if entry.target_joint not in target_names:
            invalid_target.add(entry.target_joint)
        source_role = classify_joint_role(entry.source_joint)
        target_role = classify_joint_role(entry.target_joint)
        if source_role in role_entries:
            role_entries[source_role].append(entry)
        if source_role and target_role and source_role != target_role:
            mismatches.append(
                (entry.source_joint, entry.target_joint, source_role, target_role)
            )

    missing_source = tuple(role for role in REQUIRED_ROLES if not role_entries.get(role))
    missing_target = tuple(
        role
        for role in REQUIRED_ROLES
        if not any(
            entry.target_joint in target_names
            and classify_joint_role(entry.target_joint) in (None, role)
            for entry in role_entries.get(role, ())
        )
    )
    duplicate_sources = tuple(sorted(name for name, count in source_counts.items() if count > 1))
    duplicate_targets = tuple(sorted(name for name, count in target_counts.items() if count > 1))
    try:
        mapping_set = MappingSet(entries=normalized_entries)
    except ValueError:
        mapping_set = None
    return MappingValidationResult(
        entries=normalized_entries,
        mapping=mapping_set,
        role_entries={role: tuple(values) for role, values in role_entries.items()},
        missing_source_roles=missing_source,
        missing_target_roles=missing_target,
        invalid_source_joints=tuple(sorted(invalid_source)),
        invalid_target_joints=tuple(sorted(invalid_target)),
        duplicate_source_joints=duplicate_sources,
        duplicate_target_joints=duplicate_targets,
        role_mismatches=tuple(mismatches),
    )


auto_map = map_skeletons
