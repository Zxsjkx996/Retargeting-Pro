"""Pure ankle-rotation compensation after V1 Root-only grounding."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .grounding import GroundingResult
from .types import CacheFrame, Diagnostic, FrameTransform, RetargetCache


Vector3 = tuple[float, float, float]
Euler3 = tuple[float, float, float]
_EPSILON = 1e-9


def _vector3(value: Sequence[float], field_name: str) -> Vector3:
    try:
        if len(value) != 3:
            raise ValueError
        result = tuple(float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must contain 3 numeric values") from exc
    if not all(math.isfinite(item) for item in result):
        raise ValueError(f"{field_name} values must be finite")
    return result  # type: ignore[return-value]


@dataclass(frozen=True)
class AnkleGroundingConfig:
    """Independent V2 ankle pass settings, expressed in radians and frames."""

    enabled: bool = False
    max_rotation_radians: float = math.radians(20.0)
    smoothing_window: int = 3
    minimum_lever_arm: float = 1e-4

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a bool")
        if (
            not math.isfinite(float(self.max_rotation_radians))
            or self.max_rotation_radians < 0.0
        ):
            raise ValueError("max_rotation_radians must be non-negative and finite")
        if isinstance(self.smoothing_window, bool) or self.smoothing_window < 1:
            raise ValueError("smoothing_window must be a positive integer")
        if int(self.smoothing_window) != self.smoothing_window:
            raise ValueError("smoothing_window must be a positive integer")
        if not math.isfinite(float(self.minimum_lever_arm)) or self.minimum_lever_arm <= 0.0:
            raise ValueError("minimum_lever_arm must be positive and finite")


@dataclass(frozen=True)
class AnkleGroundingFrameResult:
    """Per-frame ankle rotations and residuals before and after compensation."""

    frame: int
    rotations: Mapping[str, Euler3]
    corrections: Mapping[str, float]
    residuals_before: Mapping[str, float]
    residuals_after: Mapping[str, float]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible ankle compensation frame."""
        return {
            "frame": self.frame,
            "rotations": {name: list(value) for name, value in sorted(self.rotations.items())},
            "corrections": dict(sorted(self.corrections.items())),
            "residuals_before": dict(sorted(self.residuals_before.items())),
            "residuals_after": dict(sorted(self.residuals_after.items())),
        }


@dataclass(frozen=True)
class AnkleGroundingResult:
    """Compensated cache and diagnostics from the independent ankle pass."""

    cache: RetargetCache
    frames: tuple[AnkleGroundingFrameResult, ...]
    diagnostics: tuple[Diagnostic, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible ankle compensation result."""
        return {
            "cache": self.cache.to_dict(),
            "frames": [frame.to_dict() for frame in self.frames],
            "diagnostics": [item.to_dict() for item in self.diagnostics],
        }


def _contact_weight(rows: Sequence[bool], index: int, window: int) -> float:
    half = window // 2
    start = max(0, index - half)
    end = min(len(rows), index + half + 1)
    return sum(1.0 for active in rows[start:end] if active) / (end - start)


def _rotation_delta(residual: float, vector: Vector3, minimum_lever_arm: float) -> tuple[int, float] | None:
    """Return Euler axis index and delta that lowers a positive Y residual."""
    x, _, z = vector
    if abs(z) >= abs(x) and abs(z) >= minimum_lever_arm:
        return 0, residual / z
    if abs(x) >= minimum_lever_arm:
        return 2, -residual / x
    return None


def compensate_ankle_rotation(
    cache: RetargetCache,
    grounding: GroundingResult,
    ankle_joints: Mapping[str, str],
    foot_vectors_by_frame: Mapping[int, Mapping[str, Sequence[float]]],
    *,
    config: AnkleGroundingConfig | None = None,
) -> AnkleGroundingResult:
    """Apply optional, bounded ankle rotation compensation without changing Root height."""
    if not isinstance(cache, RetargetCache):
        raise TypeError("cache must be a RetargetCache")
    if not isinstance(grounding, GroundingResult):
        raise TypeError("grounding must be a GroundingResult")
    if not isinstance(ankle_joints, Mapping) or any(
        not isinstance(foot, str) or not isinstance(joint, str) or not foot or not joint
        for foot, joint in ankle_joints.items()
    ):
        raise ValueError("ankle_joints must map non-empty foot and joint names")
    settings = config or AnkleGroundingConfig()
    if not isinstance(settings, AnkleGroundingConfig):
        raise TypeError("config must be an AnkleGroundingConfig")
    grounding_by_frame = {frame.frame: frame for frame in grounding.frames}
    if {frame.frame for frame in cache.frames} != set(grounding_by_frame):
        raise ValueError("cache and grounding frames must contain the same frame numbers")

    base_rotations: dict[int, dict[str, Euler3]] = {}
    for cache_frame in cache.frames:
        base_rotations[cache_frame.frame] = {
            foot: _vector3(
                next(
                    (
                        transform.rotation
                        for transform in cache_frame.transforms
                        if transform.joint_name == joint
                    ),
                    None,
                ),
                f"ankle rotation[{foot}]",
            )
            for foot, joint in ankle_joints.items()
            if any(transform.joint_name == joint for transform in cache_frame.transforms)
        }
    missing_joints = [
        joint
        for joint in ankle_joints.values()
        if any(
            not any(transform.joint_name == joint for transform in frame.transforms)
            for frame in cache.frames
        )
    ]
    if missing_joints:
        raise ValueError("ankle joint is missing from one or more cache frames")

    contact_rows = {
        foot: [foot in grounding_by_frame[frame.frame].stable_feet for frame in cache.frames]
        for foot in ankle_joints
    }
    diagnostics: list[Diagnostic] = []
    missing_vectors: set[str] = set()
    small_levers: set[str] = set()
    limited: set[str] = set()
    corrected_frames: list[AnkleGroundingFrameResult] = []
    updated_cache_frames: list[CacheFrame] = []
    for index, cache_frame in enumerate(cache.frames):
        grounding_frame = grounding_by_frame[cache_frame.frame]
        rotations = dict(base_rotations[cache_frame.frame])
        corrections: dict[str, float] = {}
        residuals_before = dict(grounding_frame.residuals)
        residuals_after = dict(grounding_frame.residuals)
        for foot, joint in ankle_joints.items():
            residual = float(grounding_frame.residuals.get(foot, 0.0))
            correction = 0.0
            if settings.enabled and residual > 0.0:
                weight = _contact_weight(
                    contact_rows[foot], index, settings.smoothing_window
                )
                vector_values = foot_vectors_by_frame.get(cache_frame.frame, {}).get(foot)
                if weight > 0.0 and vector_values is None:
                    missing_vectors.add(foot)
                if weight > 0.0 and vector_values is not None:
                    vector = _vector3(vector_values, f"foot vector[{foot}]")
                    delta_data = _rotation_delta(
                        residual,
                        vector,
                        settings.minimum_lever_arm,
                    )
                    if delta_data is None:
                        small_levers.add(foot)
                    else:
                        axis, delta = delta_data
                        limited_delta = max(
                            -settings.max_rotation_radians,
                            min(settings.max_rotation_radians, delta),
                        )
                        if abs(limited_delta) >= settings.max_rotation_radians - _EPSILON:
                            limited.add(foot)
                        correction = limited_delta * weight
                        derivative = -vector[2] if axis == 0 else vector[0]
                        predicted = residual + derivative * correction
                        if predicted < 0.0:
                            correction = -residual / derivative if derivative else 0.0
                            correction *= weight
                            predicted = max(0.0, residual + derivative * correction)
                        residuals_after[foot] = predicted
                        current = list(rotations[foot])
                        current[axis] += correction
                        rotations[foot] = tuple(current)  # type: ignore[assignment]
            corrections[foot] = correction
        corrected_frames.append(
            AnkleGroundingFrameResult(
                frame=cache_frame.frame,
                rotations=rotations,
                corrections=corrections,
                residuals_before=residuals_before,
                residuals_after=residuals_after,
            )
        )
        transforms = tuple(
            FrameTransform(
                transform.joint_name,
                next(
                    (
                        corrected_frames[-1].rotations[foot]
                        for foot, joint_name in ankle_joints.items()
                        if joint_name == transform.joint_name
                    ),
                    transform.rotation,
                ),
                transform.translation,
            )
            for transform in cache_frame.transforms
        )
        updated_cache_frames.append(CacheFrame(cache_frame.frame, transforms))
    if missing_vectors:
        diagnostics.append(
            Diagnostic.warning(
                "ANKLE_FOOT_VECTOR_MISSING",
                "Some ankle compensation frames had no foot vector and were skipped.",
                {"feet": sorted(missing_vectors)},
            )
        )
    if small_levers:
        diagnostics.append(
            Diagnostic.warning(
                "ANKLE_LEVER_ARM_TOO_SMALL",
                "Some foot vectors had insufficient horizontal lever arm for rotation compensation.",
                {"feet": sorted(small_levers)},
            )
        )
    if limited:
        diagnostics.append(
            Diagnostic.info(
                "ANKLE_ROTATION_LIMIT_REACHED",
                "Ankle compensation was limited by the configured maximum rotation.",
                {"feet": sorted(limited), "max_rotation_radians": settings.max_rotation_radians},
            )
        )
    return AnkleGroundingResult(
        cache=RetargetCache(frames=tuple(updated_cache_frames)),
        frames=tuple(corrected_frames),
        diagnostics=tuple(diagnostics),
    )
