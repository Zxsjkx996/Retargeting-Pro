"""Pure template offset post-processing and concentrated animation diagnostics."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .types import (
    CacheFrame,
    Diagnostic,
    FrameTransform,
    JointTransformSample,
    OffsetSettings,
    RetargetCache,
)


Vector3 = tuple[float, float, float]


class OffsetError(ValueError):
    """Raised when offset post-processing input is invalid."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(code: str, message: str, details: Mapping[str, Any] | None = None) -> OffsetError:
    return OffsetError(Diagnostic.blocking(code, message, details or {}))


def _vector3(value: Sequence[float], field_name: str) -> Vector3:
    try:
        if len(value) != 3:
            raise ValueError
        result = tuple(float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise _error(
            "INVALID_OFFSET_VECTOR",
            f"{field_name} must contain 3 numeric values.",
        ) from exc
    if not all(math.isfinite(item) for item in result):
        raise _error("NON_FINITE_OFFSET_VECTOR", f"{field_name} values must be finite.")
    return result  # type: ignore[return-value]


def _axis_index(axis: int, field_name: str) -> int:
    if isinstance(axis, bool) or axis not in (0, 1, 2):
        raise _error("INVALID_OFFSET_AXIS", f"{field_name} must be 0, 1 or 2.")
    return axis


def apply_transform_offsets(
    transform: FrameTransform,
    offsets: OffsetSettings,
    *,
    knee_joints: Iterable[str] = (),
    elbow_joints: Iterable[str] = (),
    shoulder_joints: Iterable[str] = (),
    hip_joints: Iterable[str] = (),
    knee_axis: int = 0,
    elbow_axis: int = 0,
) -> FrameTransform:
    """Apply one template offset pass to a cached transform.

    Knee and elbow twist values are radians added to the selected local Euler axis.
    Shoulder and hip offsets are scene-unit translation additions.  The caller
    supplies role membership because the versioned template stores values by name,
    not a second mapping schema.
    """
    if not isinstance(transform, FrameTransform):
        raise TypeError("transform must be a FrameTransform")
    if not isinstance(offsets, OffsetSettings):
        raise TypeError("offsets must be an OffsetSettings")
    knee_axis_index = _axis_index(knee_axis, "knee_axis")
    elbow_axis_index = _axis_index(elbow_axis, "elbow_axis")
    knee_names = set(knee_joints)
    elbow_names = set(elbow_joints)
    shoulder_names = set(shoulder_joints)
    hip_names = set(hip_joints)
    rotation = list(transform.rotation)
    if transform.joint_name in knee_names:
        rotation[knee_axis_index] += float(offsets.knee_twist.get(transform.joint_name, 0.0))
    if transform.joint_name in elbow_names:
        rotation[elbow_axis_index] += float(offsets.elbow_twist.get(transform.joint_name, 0.0))
    translation = list(transform.translation)
    if transform.joint_name in shoulder_names:
        shoulder_offset = _vector3(offsets.shoulder_offset, "shoulder_offset")
        translation = [translation[index] + shoulder_offset[index] for index in range(3)]
    if transform.joint_name in hip_names:
        hip_offset = _vector3(offsets.hip_offset, "hip_offset")
        translation = [translation[index] + hip_offset[index] for index in range(3)]
    return FrameTransform(
        joint_name=transform.joint_name,
        rotation=tuple(rotation),
        translation=tuple(translation),
    )


def apply_cache_offsets(
    cache: RetargetCache,
    offsets: OffsetSettings,
    *,
    knee_joints: Iterable[str] = (),
    elbow_joints: Iterable[str] = (),
    shoulder_joints: Iterable[str] = (),
    hip_joints: Iterable[str] = (),
    knee_axis: int = 0,
    elbow_axis: int = 0,
) -> RetargetCache:
    """Apply template offsets to every frame without mutating the input cache."""
    if not isinstance(cache, RetargetCache):
        raise TypeError("cache must be a RetargetCache")
    knee_names = tuple(knee_joints)
    elbow_names = tuple(elbow_joints)
    shoulder_names = tuple(shoulder_joints)
    hip_names = tuple(hip_joints)
    return RetargetCache(
        frames=tuple(
            CacheFrame(
                frame=cache_frame.frame,
                transforms=tuple(
                    apply_transform_offsets(
                        transform,
                        offsets,
                        knee_joints=knee_names,
                        elbow_joints=elbow_names,
                        shoulder_joints=shoulder_names,
                        hip_joints=hip_names,
                        knee_axis=knee_axis,
                        elbow_axis=elbow_axis,
                    )
                    for transform in cache_frame.transforms
                ),
            )
            for cache_frame in cache.frames
        )
    )


@dataclass(frozen=True)
class KneePoseSample:
    """Pure joint positions used to detect inward knee deviation."""

    frame: int
    side: str
    hip: Vector3
    knee: Vector3
    ankle: Vector3

    def __post_init__(self) -> None:
        if isinstance(self.frame, bool) or int(self.frame) != self.frame:
            raise ValueError("frame must be an integer")
        if self.side not in {"left", "right"}:
            raise ValueError("side must be left or right")
        object.__setattr__(self, "frame", int(self.frame))
        for field_name in ("hip", "knee", "ankle"):
            object.__setattr__(self, field_name, _vector3(getattr(self, field_name), field_name))


def detect_knee_valgus(
    samples: Iterable[KneePoseSample],
    *,
    threshold: float = 0.05,
) -> tuple[Diagnostic, ...]:
    """Return one aggregated warning when knees deviate inward beyond a threshold."""
    if not math.isfinite(float(threshold)) or threshold < 0.0:
        raise _error(
            "INVALID_VALGUS_THRESHOLD",
            "Valgus threshold must be non-negative and finite.",
        )
    cases: list[dict[str, Any]] = []
    for sample in samples:
        if not isinstance(sample, KneePoseSample):
            raise TypeError("samples must contain KneePoseSample values")
        leg_y = sample.ankle[1] - sample.hip[1]
        fraction = 0.5 if abs(leg_y) <= 1e-10 else (sample.knee[1] - sample.hip[1]) / leg_y
        expected_x = sample.hip[0] + fraction * (sample.ankle[0] - sample.hip[0])
        inward_sign = 1.0 if sample.side == "left" else -1.0
        inward_deviation = (sample.knee[0] - expected_x) * inward_sign
        if inward_deviation > threshold:
            cases.append(
                {
                    "frame": sample.frame,
                    "side": sample.side,
                    "inward_deviation": inward_deviation,
                }
            )
    if not cases:
        return ()
    return (
        Diagnostic.warning(
            "KNEE_VALGUS_DETECTED",
            "One or more knees deviate inward beyond the configured threshold.",
            {"threshold": threshold, "cases": cases},
        ),
    )


def detect_non_root_translation_animation(
    samples: Iterable[JointTransformSample],
    root_joint: str,
    *,
    epsilon: float = 1e-6,
) -> tuple[Diagnostic, ...]:
    """Aggregate non-Root local translation animation into one warning."""
    if not isinstance(root_joint, str) or not root_joint.strip():
        raise _error("INVALID_ROOT_JOINT", "root_joint must be a non-empty string.")
    if not math.isfinite(float(epsilon)) or epsilon < 0.0:
        raise _error("INVALID_TRANSLATION_EPSILON", "epsilon must be non-negative and finite.")
    affected: dict[str, list[int]] = {}
    for sample in samples:
        if not isinstance(sample, JointTransformSample):
            raise TypeError("samples must contain JointTransformSample values")
        if sample.joint_name == root_joint:
            continue
        if max(abs(value) for value in sample.translation) > epsilon:
            affected.setdefault(sample.joint_name, []).append(int(sample.frame))
    if not affected:
        return ()
    return (
        Diagnostic.warning(
            "NON_ROOT_TRANSLATION_IGNORED",
            "Non-Root local translation animation was detected and will be skipped.",
            {
                "joints": sorted(affected),
                "frames": {name: sorted(frames) for name, frames in affected.items()},
            },
        ),
    )
