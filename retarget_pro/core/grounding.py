"""Pure Root-only foot contact detection and grounding correction."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .types import CacheFrame, Diagnostic, FrameTransform, RetargetCache


Vector3 = tuple[float, float, float]


class GroundingError(ValueError):
    """Raised when grounding input cannot satisfy the core contract."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(code: str, message: str, details: Mapping[str, Any] | None = None) -> GroundingError:
    return GroundingError(Diagnostic.blocking(code, message, details or {}))


def _vector3(value: Sequence[float], field_name: str) -> Vector3:
    try:
        if len(value) != 3:
            raise ValueError
        result = tuple(float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise _error(
            "INVALID_GROUNDING_VECTOR",
            f"{field_name} must contain 3 numeric values.",
        ) from exc
    if not all(math.isfinite(item) for item in result):
        raise _error("NON_FINITE_GROUNDING_VECTOR", f"{field_name} values must be finite.")
    return result  # type: ignore[return-value]


@dataclass(frozen=True)
class GroundReference:
    """Pure ground height sampled by an adapter or supplied by a caller."""

    height: float
    source: str = "custom"
    node: str | None = None

    def __post_init__(self) -> None:
        try:
            height = float(self.height)
        except (TypeError, ValueError) as exc:
            raise ValueError("height must be a finite number") from exc
        if not math.isfinite(height):
            raise ValueError("height must be a finite number")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("source must be a non-empty string")
        if self.node is not None and (not isinstance(self.node, str) or not self.node.strip()):
            raise ValueError("node must be a non-empty string when provided")
        object.__setattr__(self, "height", height)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible ground reference."""
        return {"height": self.height, "source": self.source, "node": self.node}


@dataclass(frozen=True)
class GroundingConfig:
    """DEC-11 production grounding defaults, expressed in scene units and frames."""

    speed_threshold: float = 0.05
    min_contact_frames: int = 2
    double_foot_error_threshold: float = 0.05
    smoothing_window: int = 3
    contact_height_threshold: float = 0.1

    def __post_init__(self) -> None:
        if not math.isfinite(float(self.speed_threshold)) or self.speed_threshold < 0.0:
            raise ValueError("speed_threshold must be a non-negative finite number")
        if isinstance(self.min_contact_frames, bool) or self.min_contact_frames < 1:
            raise ValueError("min_contact_frames must be a positive integer")
        if int(self.min_contact_frames) != self.min_contact_frames:
            raise ValueError("min_contact_frames must be a positive integer")
        if (
            not math.isfinite(float(self.double_foot_error_threshold))
            or self.double_foot_error_threshold < 0.0
        ):
            raise ValueError("double_foot_error_threshold must be non-negative and finite")
        if isinstance(self.smoothing_window, bool) or self.smoothing_window < 1:
            raise ValueError("smoothing_window must be a positive integer")
        if int(self.smoothing_window) != self.smoothing_window:
            raise ValueError("smoothing_window must be a positive integer")
        if (
            not math.isfinite(float(self.contact_height_threshold))
            or self.contact_height_threshold < 0.0
        ):
            raise ValueError("contact_height_threshold must be non-negative and finite")


@dataclass(frozen=True)
class GroundingFrameInput:
    """Sampled target foot positions and Root translation before grounding."""

    frame: int
    root_translation: Vector3
    foot_positions: Mapping[str, Vector3]

    def __post_init__(self) -> None:
        if isinstance(self.frame, bool) or int(self.frame) != self.frame:
            raise ValueError("frame must be an integer")
        object.__setattr__(self, "frame", int(self.frame))
        object.__setattr__(
            self,
            "root_translation",
            _vector3(self.root_translation, "root_translation"),
        )
        if not isinstance(self.foot_positions, Mapping) or not self.foot_positions:
            raise ValueError("foot_positions must be a non-empty mapping")
        normalized: dict[str, Vector3] = {}
        for name, position in self.foot_positions.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("foot marker names must be non-empty strings")
            normalized[name] = _vector3(position, "foot_position")
        object.__setattr__(self, "foot_positions", normalized)


@dataclass(frozen=True)
class GroundingFrameResult:
    """Grounded Root output and measurable contact data for one frame."""

    frame: int
    root_translation: Vector3
    correction: float
    stable_feet: tuple[str, ...]
    support_foot: str | None
    residuals: Mapping[str, float]
    penetration: bool

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible grounding frame report."""
        return {
            "frame": self.frame,
            "root_translation": list(self.root_translation),
            "correction": self.correction,
            "stable_feet": list(self.stable_feet),
            "support_foot": self.support_foot,
            "residuals": dict(self.residuals),
            "penetration": self.penetration,
        }


@dataclass(frozen=True)
class GroundingResult:
    """Grounding metrics and optional cache after Root-only correction."""

    ground_y: float
    frames: tuple[GroundingFrameResult, ...]
    diagnostics: tuple[Diagnostic, ...] = ()
    cache: RetargetCache | None = None
    ground_reference: GroundReference | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible grounding report."""
        return {
            "ground_y": self.ground_y,
            "frames": [frame.to_dict() for frame in self.frames],
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "cache": self.cache.to_dict() if self.cache is not None else None,
            "ground_reference": (
                self.ground_reference.to_dict() if self.ground_reference is not None else None
            ),
        }


def calculate_ground_height(
    reference_foot_positions: Mapping[str, Sequence[float]],
    ground_offset: float = 0.0,
    ground_reference: GroundReference | None = None,
) -> float:
    """Return a selected ground height or the lowest reference foot plus an offset."""
    if ground_reference is not None and not isinstance(ground_reference, GroundReference):
        raise _error("INVALID_GROUND_REFERENCE", "ground_reference must be a GroundReference.")
    if ground_reference is None and (
        not isinstance(reference_foot_positions, Mapping) or not reference_foot_positions
    ):
        raise _error("MISSING_REFERENCE_FEET", "Reference foot positions are required.")
    try:
        offset = float(ground_offset)
    except (TypeError, ValueError) as exc:
        raise _error("INVALID_GROUND_OFFSET", "Ground offset must be numeric.") from exc
    if not math.isfinite(offset):
        raise _error("INVALID_GROUND_OFFSET", "Ground offset must be finite.")
    if ground_reference is not None:
        return ground_reference.height + offset
    heights = [
        _vector3(position, "reference_foot_position")[1]
        for position in reference_foot_positions.values()
    ]
    return min(heights) + offset


def _coerce_frame(value: GroundingFrameInput | Mapping[str, Any]) -> GroundingFrameInput:
    if isinstance(value, GroundingFrameInput):
        return value
    if not isinstance(value, Mapping):
        raise _error(
            "INVALID_GROUNDING_FRAME",
            "Grounding frames must be GroundingFrameInput values.",
        )
    try:
        return GroundingFrameInput(
            frame=value["frame"],
            root_translation=value["root_translation"],
            foot_positions=value["foot_positions"],
        )
    except KeyError as exc:
        raise _error(
            "INVALID_GROUNDING_FRAME",
            "Grounding frame is missing a required field.",
            {"field": str(exc)},
        ) from exc


def _contact_data(
    frames: Sequence[GroundingFrameInput],
    ground_y: float,
    config: GroundingConfig,
) -> tuple[list[dict[str, bool]], list[dict[str, float]]]:
    names = sorted({name for frame in frames for name in frame.foot_positions})
    contacts: list[dict[str, bool]] = []
    speeds: list[dict[str, float]] = []
    for index, frame in enumerate(frames):
        contact_row: dict[str, bool] = {}
        speed_row: dict[str, float] = {}
        previous = frames[index - 1] if index else None
        frame_delta = frame.frame - previous.frame if previous is not None else 1
        if frame_delta <= 0:
            raise _error(
                "GROUNDING_FRAME_ORDER_INVALID",
                "Grounding frames must be strictly increasing.",
            )
        for name in names:
            position = frame.foot_positions.get(name)
            previous_position = previous.foot_positions.get(name) if previous else None
            speed = (
                abs(position[1] - previous_position[1]) / frame_delta
                if position is not None and previous_position is not None
                else 0.0
            )
            speed_row[name] = speed
            contact_row[name] = bool(
                position is not None
                and position[1] <= ground_y + config.contact_height_threshold
                and speed <= config.speed_threshold
            )
        contacts.append(contact_row)
        speeds.append(speed_row)
    stable = [dict(row) for row in contacts]
    for name in names:
        start = 0
        while start < len(frames):
            while start < len(frames) and not contacts[start][name]:
                stable[start][name] = False
                start += 1
            end = start
            while end < len(frames) and contacts[end][name]:
                end += 1
            if end - start < config.min_contact_frames:
                for index in range(start, end):
                    stable[index][name] = False
            start = end
    return stable, speeds


def ground_frames(
    frames: Iterable[GroundingFrameInput | Mapping[str, Any]],
    reference_foot_positions: Mapping[str, Sequence[float]],
    *,
    config: GroundingConfig | None = None,
    ground_offset: float = 0.0,
    ground_reference: GroundReference | None = None,
) -> GroundingResult:
    """Detect contacts and apply Root-only corrections to sampled frames."""
    settings = config or GroundingConfig()
    normalized = sorted((_coerce_frame(frame) for frame in frames), key=lambda item: item.frame)
    if not normalized:
        raise _error("MISSING_GROUNDING_FRAMES", "At least one grounding frame is required.")
    if len({frame.frame for frame in normalized}) != len(normalized):
        raise _error("DUPLICATE_GROUNDING_FRAME", "Grounding frame numbers must be unique.")
    ground_y = calculate_ground_height(
        reference_foot_positions,
        ground_offset,
        ground_reference,
    )
    stable_rows, speed_rows = _contact_data(normalized, ground_y, settings)
    raw_corrections = [
        max(0.0, ground_y - min(position[1] for position in frame.foot_positions.values()))
        for frame in normalized
    ]
    corrections: list[float] = []
    for index, raw in enumerate(raw_corrections):
        start = max(0, index - settings.smoothing_window + 1)
        average = sum(raw_corrections[start : index + 1]) / (index - start + 1)
        corrections.append(max(raw, average))
    diagnostics: list[Diagnostic] = []
    conflict_frames: list[int] = []
    no_support_frames: list[int] = []
    results: list[GroundingFrameResult] = []
    for index, frame in enumerate(normalized):
        stable_feet = tuple(sorted(name for name, active in stable_rows[index].items() if active))
        support_foot: str | None = None
        if len(stable_feet) == 1:
            support_foot = stable_feet[0]
        elif len(stable_feet) >= 2:
            stable_heights = {name: frame.foot_positions[name][1] for name in stable_feet}
            height_delta = max(stable_heights.values()) - min(stable_heights.values())
            if height_delta > settings.double_foot_error_threshold:
                conflict_frames.append(frame.frame)
                support_foot = min(
                    stable_feet,
                    key=lambda name: (speed_rows[index][name], stable_heights[name], name),
                )
            else:
                support_foot = "+".join(stable_feet)
        else:
            no_support_frames.append(frame.frame)
        correction = corrections[index]
        root_translation = (
            frame.root_translation[0],
            frame.root_translation[1] + correction,
            frame.root_translation[2],
        )
        residuals = {
            name: position[1] + correction - ground_y
            for name, position in frame.foot_positions.items()
        }
        penetration = any(value < -1e-9 for value in residuals.values())
        if penetration:
            raise _error(
                "GROUNDING_PENETRATION_REMAINED",
                "Root-only correction left a foot marker below ground.",
                {"frame": frame.frame, "residuals": residuals},
            )
        results.append(
            GroundingFrameResult(
                frame=frame.frame,
                root_translation=root_translation,
                correction=correction,
                stable_feet=stable_feet,
                support_foot=support_foot,
                residuals=residuals,
                penetration=penetration,
            )
        )
    if conflict_frames:
        diagnostics.append(
            Diagnostic.warning(
                "GROUNDING_DOUBLE_FOOT_CONFLICT",
                "Stable feet differ beyond the configured height threshold; "
                "the more stable foot was used.",
                {
                    "frames": conflict_frames,
                    "threshold": settings.double_foot_error_threshold,
                },
            )
        )
    if no_support_frames:
        diagnostics.append(
            Diagnostic.info(
                "GROUNDING_NO_STABLE_SUPPORT",
                "Some frames had no stable support foot; Root correction still "
                "prevented penetration.",
                {"frames": no_support_frames},
            )
        )
    return GroundingResult(
        ground_y=ground_y,
        frames=tuple(results),
        diagnostics=tuple(diagnostics),
        ground_reference=ground_reference,
    )


def ground_cache(
    cache: RetargetCache,
    foot_positions_by_frame: Mapping[int, Mapping[str, Sequence[float]]],
    reference_foot_positions: Mapping[str, Sequence[float]],
    root_joint: str,
    *,
    config: GroundingConfig | None = None,
    ground_offset: float = 0.0,
    ground_reference: GroundReference | None = None,
) -> GroundingResult:
    """Apply grounding corrections to Root translations in an existing cache."""
    if not isinstance(cache, RetargetCache):
        raise TypeError("cache must be a RetargetCache")
    if not isinstance(root_joint, str) or not root_joint.strip():
        raise _error("INVALID_ROOT_JOINT", "root_joint must be a non-empty string.")
    inputs: list[GroundingFrameInput] = []
    for cache_frame in cache.frames:
        root = next(
            (
                transform
                for transform in cache_frame.transforms
                if transform.joint_name == root_joint
            ),
            None,
        )
        if root is None:
            raise _error(
                "ROOT_TRANSFORM_MISSING",
                "Cache frame does not contain the requested Root transform.",
                {"frame": cache_frame.frame, "root_joint": root_joint},
            )
        if cache_frame.frame not in foot_positions_by_frame:
            raise _error(
                "FOOT_SAMPLE_MISSING",
                "Cache frame has no corresponding foot sample.",
                {"frame": cache_frame.frame},
            )
        inputs.append(
            GroundingFrameInput(
                frame=cache_frame.frame,
                root_translation=root.translation,
                foot_positions=foot_positions_by_frame[cache_frame.frame],
            )
        )
    result = ground_frames(
        inputs,
        reference_foot_positions,
        config=config,
        ground_offset=ground_offset,
        ground_reference=ground_reference,
    )
    grounded_by_frame = {frame.frame: frame for frame in result.frames}
    grounded_frames: list[CacheFrame] = []
    for cache_frame in cache.frames:
        grounded = grounded_by_frame[cache_frame.frame]
        transforms = tuple(
            FrameTransform(
                transform.joint_name,
                transform.rotation,
                (
                    grounded.root_translation
                    if transform.joint_name == root_joint
                    else transform.translation
                ),
            )
            for transform in cache_frame.transforms
        )
        grounded_frames.append(CacheFrame(cache_frame.frame, transforms))
    return GroundingResult(
        ground_y=result.ground_y,
        frames=result.frames,
        diagnostics=result.diagnostics,
        cache=RetargetCache(frames=tuple(grounded_frames)),
        ground_reference=result.ground_reference,
    )
