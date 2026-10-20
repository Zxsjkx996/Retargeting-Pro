"""Pure skeleton hierarchy traversal and V1 humanoid validation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .types import Diagnostic, JointSpec, SkeletonSnapshot, error_result, success_result


REQUIRED_ROLES = (
    "hips",
    "spine",
    "left_upper_leg",
    "left_lower_leg",
    "left_foot",
    "right_upper_leg",
    "right_lower_leg",
    "right_foot",
)
OPTIONAL_ROLE_FEATURES = {
    "head": "head_retarget",
    "left_upper_arm": "upper_body_retarget",
    "right_upper_arm": "upper_body_retarget",
    "left_lower_arm": "upper_body_retarget",
    "right_lower_arm": "upper_body_retarget",
    "left_hand": "hand_detail",
    "right_hand": "hand_detail",
    "left_toe": "foot_contact_precision",
    "right_toe": "foot_contact_precision",
}
_EPSILON = 1e-8


class SkeletonError(ValueError):
    """Raised for direct hierarchy operations on an invalid skeleton."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class SkeletonHierarchy:
    """Immutable hierarchy view over a pure ``SkeletonSnapshot``."""

    snapshot: SkeletonSnapshot

    def __post_init__(self) -> None:
        diagnostic = _structure_diagnostic(self.snapshot)
        if diagnostic is not None:
            raise SkeletonError(diagnostic)

    @property
    def joint_names(self) -> tuple[str, ...]:
        """Return joint names in snapshot order."""
        return tuple(joint.name for joint in self.snapshot.joints)

    def joint(self, name: str) -> JointSpec:
        """Return a joint by name."""
        for joint in self.snapshot.joints:
            if joint.name == name:
                return joint
        raise KeyError(name)

    def children(self, name: str) -> tuple[str, ...]:
        """Return direct child names in snapshot order."""
        self.joint(name)
        return tuple(joint.name for joint in self.snapshot.joints if joint.parent == name)

    def ancestors(self, name: str) -> tuple[str, ...]:
        """Return parent names from immediate parent to root."""
        current = self.joint(name).parent
        result: list[str] = []
        while current is not None:
            result.append(current)
            current = self.joint(current).parent
        return tuple(result)

    def descendants(self, name: str) -> tuple[str, ...]:
        """Return all descendants in deterministic depth-first order."""
        self.joint(name)
        result: list[str] = []

        def visit(parent: str) -> None:
            for child in self.children(parent):
                result.append(child)
                visit(child)

        visit(name)
        return tuple(result)


def _structure_diagnostic(snapshot: SkeletonSnapshot) -> Diagnostic | None:
    names = [joint.name for joint in snapshot.joints]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        return Diagnostic.blocking(
            "DUPLICATE_JOINT_NAMES",
            "Skeleton contains duplicate joint names.",
            {"joint_names": duplicates},
        )
    name_set = set(names)
    if snapshot.root_name not in name_set:
        return Diagnostic.blocking(
            "ROOT_JOINT_MISSING",
            "Skeleton root is not present in the joint list.",
            {"root_name": snapshot.root_name},
        )
    roots = [joint.name for joint in snapshot.joints if joint.parent is None]
    if roots != [snapshot.root_name]:
        return Diagnostic.blocking(
            "INVALID_ROOT_STRUCTURE",
            "Skeleton must contain exactly one root joint.",
            {"expected_root": snapshot.root_name, "roots": roots},
        )
    unknown_parents = sorted(
        {
            joint.parent
            for joint in snapshot.joints
            if joint.parent is not None and joint.parent not in name_set
        }
    )
    if unknown_parents:
        return Diagnostic.blocking(
            "UNKNOWN_PARENT_JOINT",
            "Skeleton contains a joint whose parent is missing.",
            {"parent_names": unknown_parents},
        )
    reachable: set[str] = set()
    visiting: set[str] = set()

    def visit(name: str) -> bool:
        if name in visiting:
            return False
        if name in reachable:
            return True
        visiting.add(name)
        children = [joint.name for joint in snapshot.joints if joint.parent == name]
        if not all(visit(child) for child in children):
            return False
        visiting.remove(name)
        reachable.add(name)
        return True

    if not visit(snapshot.root_name) or reachable != name_set:
        return Diagnostic.blocking(
            "INVALID_SKELETON_HIERARCHY",
            "Skeleton hierarchy contains a cycle or disconnected joint.",
            {"unreachable_joints": sorted(name_set - reachable)},
        )
    return None


def _normalize_roles(
    roles: Mapping[str, str | Sequence[str]],
) -> dict[str, tuple[str, ...]]:
    normalized: dict[str, tuple[str, ...]] = {}
    for role, value in roles.items():
        if isinstance(value, str):
            normalized[role] = (value,) if value else ()
        else:
            normalized[role] = tuple(value)
    return normalized


def _transform_diagnostic(snapshot: SkeletonSnapshot) -> Diagnostic | None:
    if snapshot.up_axis != "Y":
        return Diagnostic.blocking(
            "UNSUPPORTED_UP_AXIS",
            "V1 requires a Y-up skeleton.",
            {"up_axis": snapshot.up_axis},
        )
    negative = [
        joint.name
        for joint in snapshot.joints
        if any(value < 0.0 for value in joint.scale)
    ]
    if negative:
        return Diagnostic.blocking(
            "NEGATIVE_SCALE",
            "V1 does not support negative joint scale.",
            {"joints": negative},
        )
    zero = [
        joint.name
        for joint in snapshot.joints
        if any(abs(value) <= _EPSILON for value in joint.scale)
    ]
    if zero:
        return Diagnostic.blocking(
            "ZERO_SCALE",
            "V1 does not support zero joint scale.",
            {"joints": zero},
        )
    non_uniform = [
        joint.name
        for joint in snapshot.joints
        if max(joint.scale) - min(joint.scale) > _EPSILON
    ]
    if non_uniform:
        return Diagnostic.blocking(
            "NON_UNIFORM_SCALE",
            "V1 only supports positive uniform joint scale.",
            {"joints": non_uniform},
        )
    shear = [
        joint.name
        for joint in snapshot.joints
        if any(abs(value) > _EPSILON for value in joint.shear)
    ]
    if shear:
        return Diagnostic.blocking(
            "SHEAR_NOT_SUPPORTED",
            "V1 does not support joint shear.",
            {"joints": shear},
        )
    return None


def validate_skeleton(
    snapshot: SkeletonSnapshot,
    roles: Mapping[str, str | Sequence[str]],
) -> dict[str, Any]:
    """Validate hierarchy, humanoid requirements and V1 transform restrictions."""
    if not isinstance(snapshot, SkeletonSnapshot):
        raise TypeError("snapshot must be a SkeletonSnapshot")
    if not isinstance(roles, Mapping):
        raise TypeError("roles must be a mapping")

    structure_error = _structure_diagnostic(snapshot)
    if structure_error is not None:
        return error_result(structure_error)
    transform_error = _transform_diagnostic(snapshot)
    if transform_error is not None:
        return error_result(transform_error)
    try:
        normalized_roles = _normalize_roles(roles)
    except (TypeError, ValueError) as exc:
        return error_result(
            Diagnostic.blocking(
                "INVALID_ROLE_ASSIGNMENTS",
                "Skeleton roles must contain joint names or sequences of joint names.",
                {"reason": str(exc)},
            )
        )

    joint_names = set(joint.name for joint in snapshot.joints)
    missing_required = [
        role for role in REQUIRED_ROLES if not normalized_roles.get(role)
    ]
    if missing_required:
        return error_result(
            Diagnostic.blocking(
                "REQUIRED_JOINTS_MISSING",
                "Required humanoid joints are missing.",
                {"missing_roles": missing_required},
            )
        )
    assigned_missing = sorted(
        {
            joint_name
            for names in normalized_roles.values()
            for joint_name in names
            if joint_name not in joint_names
        }
    )
    if assigned_missing:
        return error_result(
            Diagnostic.blocking(
                "ROLE_JOINT_NOT_FOUND",
                "A humanoid role references a joint absent from the skeleton.",
                {"joint_names": assigned_missing},
            )
        )

    missing_optional = sorted(
        role for role in OPTIONAL_ROLE_FEATURES if not normalized_roles.get(role)
    )
    warnings: list[Diagnostic] = []
    if missing_optional:
        degraded_features = sorted(
            {OPTIONAL_ROLE_FEATURES[role] for role in missing_optional}
        )
        warnings.append(
            Diagnostic.warning(
                "OPTIONAL_JOINTS_MISSING",
                "Optional humanoid joints are missing; related features are degraded.",
                {
                    "missing_roles": missing_optional,
                    "degraded_features": degraded_features,
                },
            )
        )
    data = {
        "root_name": snapshot.root_name,
        "joint_count": len(snapshot.joints),
        "animated_joint_count": sum(joint.has_animation for joint in snapshot.joints),
        "roles": {role: list(names) for role, names in normalized_roles.items()},
    }
    return success_result(data, warnings)
