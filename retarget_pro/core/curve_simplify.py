"""RDP-style Root Motion curve reduction with frame-by-frame error metrics."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .root_motion import RootMotionCurve, RootMotionSample, extract_root_motion
from .types import Diagnostic, RetargetCache


_PROFILES = {
    "baseline": (0.5, 0.3, 0.3, 1),
    "walk": (1.0, 0.5, 0.5, 2),
    "run": (0.3, 0.2, 0.1, 1),
    "in_place": (0.05, 0.05, 0.1, 1),
}


@dataclass(frozen=True)
class SimplificationConfig:
    """DEC-23 reduction settings; disabled by default."""

    enabled: bool = False
    profile: str = "baseline"
    position_max_error_cm: float | None = None
    position_rms_error_cm: float | None = None
    rotation_max_error_degrees: float | None = None
    sample_interval_frames: int | None = None
    minimum_keyframe_ratio: float = 0.30
    retry_factor: float = 0.5

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a bool")
        if self.profile not in _PROFILES:
            raise ValueError("profile must be baseline, walk, run, or in_place")
        defaults = _PROFILES[self.profile]
        for field_name, default in zip(
            (
                "position_max_error_cm",
                "position_rms_error_cm",
                "rotation_max_error_degrees",
                "sample_interval_frames",
            ),
            defaults,
        ):
            value = getattr(self, field_name)
            if value is None:
                object.__setattr__(self, field_name, default)
        for field_name in (
            "position_max_error_cm",
            "position_rms_error_cm",
            "rotation_max_error_degrees",
            "minimum_keyframe_ratio",
            "retry_factor",
        ):
            value = float(getattr(self, field_name))
            if not math.isfinite(value) or value < 0.0:
                raise ValueError(f"{field_name} must be non-negative and finite")
        if not 0.0 < self.minimum_keyframe_ratio <= 1.0:
            raise ValueError("minimum_keyframe_ratio must be in (0, 1]")
        if not 0.0 < self.retry_factor < 1.0:
            raise ValueError("retry_factor must be between 0 and 1")
        if isinstance(self.sample_interval_frames, bool) or self.sample_interval_frames < 1:
            raise ValueError("sample_interval_frames must be a positive integer")
        if int(self.sample_interval_frames) != self.sample_interval_frames:
            raise ValueError("sample_interval_frames must be a positive integer")
        if self.profile == "run" and self.sample_interval_frames != 1:
            raise ValueError("run profile requires per-frame sampling")


@dataclass(frozen=True)
class SimplificationMetrics:
    """Frame-by-frame world-space position and Root Yaw error statistics."""

    original_keyframes: int
    simplified_keyframes: int
    max_position_error_cm: float
    rms_position_error_cm: float
    p95_position_error_cm: float
    max_rotation_error_degrees: float
    rms_rotation_error_degrees: float
    p95_rotation_error_degrees: float
    position_threshold_cm: float
    rms_threshold_cm: float
    rotation_threshold_degrees: float
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-compatible simplification metrics."""
        return {
            "original_keyframes": self.original_keyframes,
            "simplified_keyframes": self.simplified_keyframes,
            "max_position_error_cm": self.max_position_error_cm,
            "rms_position_error_cm": self.rms_position_error_cm,
            "p95_position_error_cm": self.p95_position_error_cm,
            "max_rotation_error_degrees": self.max_rotation_error_degrees,
            "rms_rotation_error_degrees": self.rms_rotation_error_degrees,
            "p95_rotation_error_degrees": self.p95_rotation_error_degrees,
            "position_threshold_cm": self.position_threshold_cm,
            "rms_threshold_cm": self.rms_threshold_cm,
            "rotation_threshold_degrees": self.rotation_threshold_degrees,
            "passed": self.passed,
        }


@dataclass(frozen=True)
class SimplificationResult:
    """Pure reduction output; the source cache remains unchanged."""

    curve: RootMotionCurve
    kept_frames: tuple[int, ...]
    metrics: SimplificationMetrics
    diagnostics: tuple[Diagnostic, ...] = ()
    applied: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-compatible reduction output."""
        return {
            "kept_frames": list(self.kept_frames),
            "metrics": self.metrics.to_dict(),
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "applied": self.applied,
            "curve": self.curve.to_dict(),
        }


def _unwrap_angles(samples: Sequence[RootMotionSample]) -> list[float]:
    values = [samples[0].yaw]
    for sample in samples[1:]:
        value = sample.yaw
        previous = values[-1]
        while value - previous > math.pi:
            value -= math.tau
        while value - previous < -math.pi:
            value += math.tau
        values.append(value)
    return values


def _interpolate(samples: Sequence[RootMotionSample], yaws: Sequence[float], left: int, right: int, index: int) -> tuple[float, float, float]:
    if left == right:
        sample = samples[left]
        return sample.horizontal_position[0], sample.horizontal_position[1], yaws[left]
    alpha = (index - left) / (right - left)
    start = samples[left]
    end = samples[right]
    return (
        start.horizontal_position[0] + alpha * (end.horizontal_position[0] - start.horizontal_position[0]),
        start.horizontal_position[1] + alpha * (end.horizontal_position[1] - start.horizontal_position[1]),
        yaws[left] + alpha * (yaws[right] - yaws[left]),
    )


def _errors(samples: Sequence[RootMotionSample], yaws: Sequence[float], kept: Sequence[int]) -> tuple[list[float], list[float]]:
    positions: list[float] = []
    rotations: list[float] = []
    for index, sample in enumerate(samples):
        left = max(item for item in kept if item <= index)
        right = min(item for item in kept if item >= index)
        x, z, yaw = _interpolate(samples, yaws, left, right, index)
        positions.append(math.hypot(sample.horizontal_position[0] - x, sample.horizontal_position[1] - z))
        rotations.append(abs(math.degrees(yaws[index] - yaw)))
    return positions, rotations


def _rdp_indices(samples: Sequence[RootMotionSample], yaws: Sequence[float], position_tolerance: float, rotation_tolerance: float) -> tuple[int, ...]:
    kept: set[int] = {0, len(samples) - 1}

    def split(left: int, right: int) -> None:
        if right - left <= 1:
            return
        worst_index = -1
        worst_error = 0.0
        for index in range(left + 1, right):
            x, z, yaw = _interpolate(samples, yaws, left, right, index)
            position_error = math.hypot(
                samples[index].horizontal_position[0] - x,
                samples[index].horizontal_position[1] - z,
            )
            rotation_error = abs(math.degrees(yaws[index] - yaw))
            normalized = max(
                position_error / position_tolerance if position_tolerance else float("inf"),
                rotation_error / rotation_tolerance if rotation_tolerance else float("inf"),
            )
            if normalized > worst_error:
                worst_error = normalized
                worst_index = index
        if worst_index >= 0 and worst_error > 1.0:
            kept.add(worst_index)
            split(left, worst_index)
            split(worst_index, right)

    split(0, len(samples) - 1)
    return tuple(sorted(kept))


def _percentile(values: Sequence[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _metrics(
    samples: Sequence[RootMotionSample],
    yaws: Sequence[float],
    kept: Sequence[int],
    config: SimplificationConfig,
) -> SimplificationMetrics:
    positions, rotations = _errors(samples, yaws, kept)
    position_rms = math.sqrt(sum(value * value for value in positions) / len(positions))
    rotation_rms = math.sqrt(sum(value * value for value in rotations) / len(rotations))
    max_position = max(positions, default=0.0)
    max_rotation = max(rotations, default=0.0)
    passed = (
        max_position <= config.position_max_error_cm + 1e-9
        and position_rms <= config.position_rms_error_cm + 1e-9
        and max_rotation <= config.rotation_max_error_degrees + 1e-9
    )
    return SimplificationMetrics(
        original_keyframes=len(samples),
        simplified_keyframes=len(kept),
        max_position_error_cm=max_position,
        rms_position_error_cm=position_rms,
        p95_position_error_cm=_percentile(positions, 0.95),
        max_rotation_error_degrees=max_rotation,
        rms_rotation_error_degrees=rotation_rms,
        p95_rotation_error_degrees=_percentile(rotations, 0.95),
        position_threshold_cm=config.position_max_error_cm,
        rms_threshold_cm=config.position_rms_error_cm,
        rotation_threshold_degrees=config.rotation_max_error_degrees,
        passed=passed,
    )


def simplify_root_motion(
    cache: RetargetCache,
    root_joint: str,
    *,
    config: SimplificationConfig | None = None,
) -> SimplificationResult:
    """Reduce Root Motion keys while retaining the source cache and error evidence."""
    settings = config or SimplificationConfig()
    curve = extract_root_motion(cache, root_joint)
    samples = curve.samples
    yaws = _unwrap_angles(samples)
    all_indices = tuple(range(len(samples)))
    if not settings.enabled or len(samples) <= 2:
        metrics = _metrics(samples, yaws, all_indices, settings)
        return SimplificationResult(curve, tuple(sample.frame for sample in samples), metrics, applied=False)

    kept = _rdp_indices(
        samples,
        yaws,
        settings.position_max_error_cm,
        settings.rotation_max_error_degrees,
    )
    metrics = _metrics(samples, yaws, kept, settings)
    diagnostics: list[Diagnostic] = []
    applied = True
    if len(kept) / len(samples) < settings.minimum_keyframe_ratio:
        diagnostics.append(
            Diagnostic.warning(
                "CURVE_SIMPLIFICATION_OVER_REDUCED",
                "Simplification retained fewer than the configured minimum keyframe ratio; raw keys were kept.",
                {"ratio": len(kept) / len(samples), "minimum_ratio": settings.minimum_keyframe_ratio},
            )
        )
        kept = all_indices
        metrics = _metrics(samples, yaws, kept, settings)
        applied = False
    if not metrics.passed and applied:
        retry = SimplificationConfig(
            enabled=True,
            profile=settings.profile,
            position_max_error_cm=settings.position_max_error_cm * settings.retry_factor,
            position_rms_error_cm=settings.position_rms_error_cm * settings.retry_factor,
            rotation_max_error_degrees=settings.rotation_max_error_degrees * settings.retry_factor,
            sample_interval_frames=settings.sample_interval_frames,
            minimum_keyframe_ratio=settings.minimum_keyframe_ratio,
            retry_factor=settings.retry_factor,
        )
        retry_kept = _rdp_indices(samples, yaws, retry.position_max_error_cm, retry.rotation_max_error_degrees)
        retry_metrics = _metrics(samples, yaws, retry_kept, retry)
        if retry_metrics.passed and len(retry_kept) / len(samples) >= settings.minimum_keyframe_ratio:
            diagnostics.append(
                Diagnostic.info(
                    "CURVE_SIMPLIFICATION_RETRY_APPLIED",
                    "The simplifier tightened tolerances by the configured retry factor.",
                    {"retry_factor": settings.retry_factor},
                )
            )
            kept, metrics = retry_kept, retry_metrics
        else:
            diagnostics.append(
                Diagnostic.warning(
                    "CURVE_SIMPLIFICATION_FALLBACK_RAW",
                    "Simplified keys exceeded the error budget; raw keys were kept.",
                    {"max_position_error_cm": metrics.max_position_error_cm, "max_rotation_error_degrees": metrics.max_rotation_error_degrees},
                )
            )
            kept = all_indices
            metrics = _metrics(samples, yaws, kept, settings)
            applied = False
    return SimplificationResult(
        curve=curve,
        kept_frames=tuple(samples[index].frame for index in kept),
        metrics=metrics,
        diagnostics=tuple(diagnostics),
        applied=applied and len(kept) < len(samples),
    )
