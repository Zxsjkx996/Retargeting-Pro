"""Pure Root Motion extraction, in-place conversion, and round-trip data contracts."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .types import CacheFrame, Diagnostic, FrameTransform, RetargetCache


Vector3 = tuple[float, float, float]
ROOT_MOTION_META_CURVES = ("Alpha", "Loop", "SpeedScale")


class RootMotionError(ValueError):
    """Raised when Root Motion input cannot satisfy DEC-22."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(code: str, message: str, details: Mapping[str, Any] | None = None) -> RootMotionError:
    return RootMotionError(Diagnostic.blocking(code, message, details or {}))


def _vector3(value: Sequence[float], field_name: str) -> Vector3:
    try:
        if len(value) != 3:
            raise ValueError
        result = tuple(float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise _error("ROOT_MOTION_VECTOR_INVALID", f"{field_name} must contain 3 numbers.") from exc
    if not all(math.isfinite(item) for item in result):
        raise _error("ROOT_MOTION_VECTOR_INVALID", f"{field_name} must contain finite numbers.")
    return result  # type: ignore[return-value]


@dataclass(frozen=True)
class RootMotionContract:
    """DEC-22 export and consumer contract carried with pure Root Motion data."""

    root_name: str = "root"
    root_parent: str | None = None
    fps: int = 30
    distance_unit: str = "cm"
    up_axis: str = "Y"
    scale: Vector3 = (1.0, 1.0, 1.0)
    constraints_cleared: bool = True
    ik_solvers_cleared: bool = True
    meta_curves: tuple[str, ...] = ROOT_MOTION_META_CURVES

    def __post_init__(self) -> None:
        if not isinstance(self.root_name, str) or not self.root_name.strip():
            raise ValueError("root_name must be a non-empty string")
        if self.root_parent not in (None, ""):
            raise ValueError("root_parent must be empty for a top-level Root")
        if self.fps != 30:
            raise ValueError("fps must be 30 for DEC-22")
        if self.distance_unit != "cm" or self.up_axis != "Y":
            raise ValueError("Root Motion contract requires cm and Y-up")
        object.__setattr__(self, "scale", _vector3(self.scale, "scale"))
        if self.scale != (1.0, 1.0, 1.0):
            raise ValueError("scale must be (1, 1, 1) for DEC-22")
        if not isinstance(self.constraints_cleared, bool) or not isinstance(
            self.ik_solvers_cleared, bool
        ):
            raise TypeError("constraint and IK flags must be bool values")
        if not self.constraints_cleared or not self.ik_solvers_cleared:
            raise ValueError("constraints and IK solvers must be cleared before export")
        if tuple(self.meta_curves) != ROOT_MOTION_META_CURVES:
            raise ValueError("meta_curves must contain Alpha, Loop, SpeedScale")

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON-compatible Root Motion contract."""
        return {
            "root_name": self.root_name,
            "root_parent": self.root_parent,
            "fps": self.fps,
            "distance_unit": self.distance_unit,
            "up_axis": self.up_axis,
            "scale": list(self.scale),
            "constraints_cleared": self.constraints_cleared,
            "ik_solvers_cleared": self.ik_solvers_cleared,
            "meta_curves": list(self.meta_curves),
        }


@dataclass(frozen=True)
class RootMotionSample:
    """One continuous-frame Root Motion sample."""

    frame: int
    horizontal_position: tuple[float, float]
    yaw: float

    def __post_init__(self) -> None:
        if isinstance(self.frame, bool) or int(self.frame) != self.frame:
            raise ValueError("frame must be an integer")
        position = tuple(float(value) for value in self.horizontal_position)
        if len(position) != 2 or not all(math.isfinite(value) for value in position):
            raise ValueError("horizontal_position must contain finite X/Z values")
        yaw = float(self.yaw)
        if not math.isfinite(yaw):
            raise ValueError("yaw must be finite")
        object.__setattr__(self, "frame", int(self.frame))
        object.__setattr__(self, "horizontal_position", position)
        object.__setattr__(self, "yaw", yaw)

    def to_dict(self) -> dict[str, Any]:
        """Return one JSON-compatible curve sample."""
        return {
            "frame": self.frame,
            "horizontal_position": list(self.horizontal_position),
            "yaw": self.yaw,
        }


@dataclass(frozen=True)
class RootMotionCurve:
    """Independent Root Motion curve and its fixed DEC-22 Meta curves."""

    samples: tuple[RootMotionSample, ...]
    contract: RootMotionContract = field(default_factory=RootMotionContract)
    meta_curves: Mapping[str, tuple[float, ...]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.samples:
            raise ValueError("samples must not be empty")
        if any(not isinstance(sample, RootMotionSample) for sample in self.samples):
            raise TypeError("samples must contain RootMotionSample values")
        expected = list(range(self.samples[0].frame, self.samples[-1].frame + 1))
        if [sample.frame for sample in self.samples] != expected:
            raise ValueError("Root Motion samples must cover every integer frame")
        if not isinstance(self.contract, RootMotionContract):
            raise TypeError("contract must be a RootMotionContract")
        curves = dict(self.meta_curves)
        if tuple(sorted(curves)) != tuple(sorted(ROOT_MOTION_META_CURVES)):
            raise ValueError("meta_curves must contain Alpha, Loop, SpeedScale")
        for name in ROOT_MOTION_META_CURVES:
            values = tuple(float(value) for value in curves[name])
            if len(values) != len(self.samples) or not all(math.isfinite(value) for value in values):
                raise ValueError("Meta curves must match sample count and contain finite values")
            object.__setattr__(self, "meta_curves", {**curves, name: values})

    @property
    def start_frame(self) -> int:
        """Return the first sampled frame."""
        return self.samples[0].frame

    @property
    def end_frame(self) -> int:
        """Return the last sampled frame."""
        return self.samples[-1].frame

    @property
    def step_displacement(self) -> tuple[float, float]:
        """Return the final-minus-first horizontal displacement."""
        start = self.samples[0].horizontal_position
        end = self.samples[-1].horizontal_position
        return end[0] - start[0], end[1] - start[1]

    def to_dict(self) -> dict[str, Any]:
        """Return the stable JSON-compatible Root Motion payload."""
        return {
            "contract": self.contract.to_dict(),
            "start_frame": self.start_frame,
            "end_frame": self.end_frame,
            "step_displacement": list(self.step_displacement),
            "samples": [sample.to_dict() for sample in self.samples],
            "meta_curves": {name: list(self.meta_curves[name]) for name in ROOT_MOTION_META_CURVES},
        }


def _root_transform(cache_frame: CacheFrame, root_joint: str) -> FrameTransform:
    for transform in cache_frame.transforms:
        if transform.joint_name == root_joint:
            return transform
    raise _error(
        "ROOT_MOTION_ROOT_MISSING",
        "A cache frame does not contain the requested Root transform.",
        {"frame": cache_frame.frame, "root_joint": root_joint},
    )


def extract_root_motion(
    cache: RetargetCache,
    root_joint: str,
    *,
    contract: RootMotionContract | None = None,
    root_parent: str | None = None,
    frame_rate: int = 30,
) -> RootMotionCurve:
    """Extract horizontal Root Motion and Yaw from a continuous frame cache."""
    if not isinstance(cache, RetargetCache):
        raise TypeError("cache must be a RetargetCache")
    if not isinstance(root_joint, str) or not root_joint.strip():
        raise _error("ROOT_MOTION_ROOT_INVALID", "root_joint must be a non-empty string.")
    settings = contract or RootMotionContract(root_name=root_joint.rsplit(":", 1)[-1])
    if settings.root_name != root_joint.rsplit(":", 1)[-1]:
        raise _error(
            "ROOT_MOTION_ROOT_NAME_INVALID",
            "Root joint name does not match the DEC-22 contract.",
            {"root_joint": root_joint, "expected": settings.root_name},
        )
    if root_parent not in (None, ""):
        raise _error(
            "ROOT_MOTION_ROOT_NOT_TOP_LEVEL",
            "Root Motion requires a top-level Root with no parent.",
            {"root_parent": root_parent},
        )
    if frame_rate != settings.fps:
        raise _error(
            "ROOT_MOTION_FRAME_RATE_INVALID",
            "Root Motion must be sampled at 30fps.",
            {"frame_rate": frame_rate, "expected": settings.fps},
        )
    frames = tuple(sorted(cache.frames, key=lambda frame: frame.frame))
    if not frames:
        raise _error("ROOT_MOTION_CACHE_EMPTY", "Root Motion requires at least one cache frame.")
    expected = list(range(frames[0].frame, frames[-1].frame + 1))
    if [frame.frame for frame in frames] != expected:
        raise _error(
            "ROOT_MOTION_FRAMES_NOT_CONTIGUOUS",
            "Root Motion requires a keyframe at every integer frame.",
            {"start_frame": frames[0].frame, "end_frame": frames[-1].frame},
        )
    samples = tuple(
        RootMotionSample(
            frame=frame.frame,
            horizontal_position=(root.translation[0], root.translation[2]),
            yaw=root.rotation[1],
        )
        for frame in frames
        for root in (_root_transform(frame, root_joint),)
    )
    values = {
        "Alpha": tuple(1.0 for _ in samples),
        "Loop": tuple(1.0 for _ in samples),
        "SpeedScale": tuple(1.0 for _ in samples),
    }
    return RootMotionCurve(samples=samples, contract=settings, meta_curves=values)


def make_in_place_cache(
    cache: RetargetCache,
    root_joint: str,
    curve: RootMotionCurve,
    *,
    tolerance: float = 1e-6,
) -> RetargetCache:
    """Remove horizontal Root Motion while preserving strict loop endpoints."""
    if not isinstance(cache, RetargetCache) or not isinstance(curve, RootMotionCurve):
        raise TypeError("cache and curve must use core Root Motion contracts")
    if tolerance < 0.0 or not math.isfinite(float(tolerance)):
        raise ValueError("tolerance must be non-negative and finite")
    if any(abs(value) > tolerance for value in curve.step_displacement):
        raise _error(
            "ROOT_MOTION_IN_PLACE_LOOP_MISMATCH",
            "In-place conversion requires equal first and last horizontal Root positions.",
            {"step_displacement": list(curve.step_displacement), "tolerance": tolerance},
        )
    start_x, start_z = curve.samples[0].horizontal_position
    curve_by_frame = {sample.frame: sample for sample in curve.samples}
    result_frames: list[CacheFrame] = []
    for cache_frame in cache.frames:
        sample = curve_by_frame.get(cache_frame.frame)
        if sample is None:
            raise _error("ROOT_MOTION_FRAME_MISSING", "Cache frame is missing from Root Motion curve.", {"frame": cache_frame.frame})
        transforms = tuple(
            FrameTransform(
                transform.joint_name,
                (0.0, transform.rotation[1], 0.0)
                if transform.joint_name == root_joint
                else transform.rotation,
                (
                    transform.translation[0] - start_x,
                    transform.translation[1],
                    transform.translation[2] - start_z,
                )
                if transform.joint_name == root_joint
                else transform.translation,
            )
            for transform in cache_frame.transforms
        )
        result_frames.append(CacheFrame(cache_frame.frame, transforms))
    return RetargetCache(frames=tuple(result_frames))


def combine_in_place_and_motion(
    in_place_cache: RetargetCache,
    curve: RootMotionCurve,
    root_joint: str,
) -> RetargetCache:
    """Reapply an extracted curve to an in-place cache for round-trip validation."""
    if not isinstance(in_place_cache, RetargetCache) or not isinstance(curve, RootMotionCurve):
        raise TypeError("in_place_cache and curve must use core Root Motion contracts")
    curve_by_frame = {sample.frame: sample for sample in curve.samples}
    base_x, base_z = curve.samples[0].horizontal_position
    result_frames: list[CacheFrame] = []
    for cache_frame in in_place_cache.frames:
        sample = curve_by_frame.get(cache_frame.frame)
        if sample is None:
            raise _error("ROOT_MOTION_FRAME_MISSING", "In-place cache frame is missing from curve.", {"frame": cache_frame.frame})
        transforms = tuple(
            FrameTransform(
                transform.joint_name,
                (0.0, sample.yaw, 0.0) if transform.joint_name == root_joint else transform.rotation,
                (
                    transform.translation[0] + base_x,
                    transform.translation[1],
                    transform.translation[2] + base_z,
                )
                if transform.joint_name == root_joint
                else transform.translation,
            )
            for transform in cache_frame.transforms
        )
        result_frames.append(CacheFrame(cache_frame.frame, transforms))
    return RetargetCache(frames=tuple(result_frames))
