"""Maya-independent data contracts shared by the Retarget Pro core."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence


class DiagnosticLevel(str, Enum):
    """Severity levels used by all core diagnostics."""

    BLOCKING = "blocking"
    WARNING = "warning"
    INFO = "info"


class ProgressStage(str, Enum):
    """Stages exposed to a future UI without importing Maya or Qt."""

    CALCULATING = "calculating"
    BAKING = "baking"


@dataclass(frozen=True)
class ProgressEvent:
    """One immutable progress update emitted by a calculation or bake."""

    stage: ProgressStage
    completed: int
    total: int
    message: str = ""
    cancellable: bool = True
    cancelled: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.stage, ProgressStage):
            raise ValueError("stage must be a ProgressStage")
        if isinstance(self.completed, bool) or int(self.completed) != self.completed:
            raise ValueError("completed must be an integer")
        if isinstance(self.total, bool) or int(self.total) != self.total:
            raise ValueError("total must be an integer")
        if self.completed < 0 or self.total < 0 or self.completed > self.total:
            raise ValueError("progress values must satisfy 0 <= completed <= total")
        if not isinstance(self.message, str):
            raise TypeError("message must be a string")
        if not isinstance(self.cancellable, bool) or not isinstance(self.cancelled, bool):
            raise TypeError("cancellable and cancelled must be bool values")

    @property
    def fraction(self) -> float:
        """Return normalized progress, treating an empty task as complete."""
        return 1.0 if self.total == 0 else self.completed / self.total

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible progress event."""
        return {
            "stage": self.stage.value,
            "completed": self.completed,
            "total": self.total,
            "fraction": self.fraction,
            "message": self.message,
            "cancellable": self.cancellable,
            "cancelled": self.cancelled,
        }


def _json_value(value: Any) -> Any:
    """Convert immutable tuples and nested contract objects to JSON values."""
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return value


def _ensure_json_serializable(value: Any) -> None:
    """Raise a clear error when a diagnostic detail cannot cross the core boundary."""
    try:
        json.dumps(_json_value(value), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise TypeError("details must be JSON serializable") from exc


def _require_text(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("{} must be a non-empty string".format(field_name))


def _require_vector(value: Sequence[float], field_name: str, size: int) -> tuple[float, ...]:
    if len(value) != size:
        raise ValueError("{} must contain {} values".format(field_name, size))
    return tuple(float(item) for item in value)


@dataclass(frozen=True)
class Diagnostic:
    """A stable, serializable core diagnostic."""

    level: DiagnosticLevel
    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.level, DiagnosticLevel):
            raise ValueError("level must be a DiagnosticLevel")
        _require_text(self.code, "code")
        _require_text(self.message, "message")
        if not isinstance(self.details, Mapping):
            raise TypeError("details must be a mapping")
        _ensure_json_serializable(self.details)

    @classmethod
    def blocking(
        cls, code: str, message: str, details: Mapping[str, Any] | None = None
    ) -> "Diagnostic":
        """Create a blocking diagnostic."""
        return cls(DiagnosticLevel.BLOCKING, code, message, details or {})

    @classmethod
    def warning(
        cls, code: str, message: str, details: Mapping[str, Any] | None = None
    ) -> "Diagnostic":
        """Create a warning diagnostic."""
        return cls(DiagnosticLevel.WARNING, code, message, details or {})

    @classmethod
    def info(
        cls, code: str, message: str, details: Mapping[str, Any] | None = None
    ) -> "Diagnostic":
        """Create an informational diagnostic."""
        return cls(DiagnosticLevel.INFO, code, message, details or {})

    def to_dict(self) -> dict[str, Any]:
        """Return the public diagnostic representation."""
        return {
            "level": self.level.value,
            "code": self.code,
            "message": self.message,
            "details": _json_value(dict(self.details)),
        }


@dataclass(frozen=True)
class DiagnosticSummary:
    """Grouped diagnostics for one workflow result panel or API response."""

    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if any(not isinstance(item, Diagnostic) for item in self.diagnostics):
            raise TypeError("diagnostics must contain Diagnostic values")

    @property
    def blocking(self) -> tuple[Diagnostic, ...]:
        """Return diagnostics that prevent the next workflow action."""
        return tuple(item for item in self.diagnostics if item.level is DiagnosticLevel.BLOCKING)

    @property
    def warnings(self) -> tuple[Diagnostic, ...]:
        """Return warnings to display together after a task completes."""
        return tuple(item for item in self.diagnostics if item.level is DiagnosticLevel.WARNING)

    @property
    def info(self) -> tuple[Diagnostic, ...]:
        """Return informational task events."""
        return tuple(item for item in self.diagnostics if item.level is DiagnosticLevel.INFO)

    @property
    def can_continue(self) -> bool:
        """Return whether no blocking diagnostic is present."""
        return not self.blocking

    def to_dict(self) -> dict[str, Any]:
        """Return grouped diagnostics in stable display order."""
        return {
            "blocking": [item.to_dict() for item in self.blocking],
            "warnings": [item.to_dict() for item in self.warnings],
            "info": [item.to_dict() for item in self.info],
        }


def error_result(diagnostic: Diagnostic) -> dict[str, Any]:
    """Build the unified failure result required by DEC-01."""
    if not isinstance(diagnostic, Diagnostic):
        raise TypeError("diagnostic must be a Diagnostic")
    return {"ok": False, "error": diagnostic.to_dict()}


def success_result(data: Any, warnings: Sequence[Diagnostic] = ()) -> dict[str, Any]:
    """Build the unified success result required by DEC-01."""
    warning_dicts = []
    for diagnostic in warnings:
        if not isinstance(diagnostic, Diagnostic):
            raise TypeError("warnings must contain Diagnostic values")
        warning_dicts.append(diagnostic.to_dict())
    _ensure_json_serializable(data)
    return {"ok": True, "data": _json_value(data), "warnings": warning_dicts}


@dataclass(frozen=True)
class JointSpec:
    """Pure description of one joint in a skeleton hierarchy."""

    name: str
    parent: str | None
    length: float = 0.0
    has_animation: bool = False
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    shear: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        _require_text(self.name, "name")
        if self.parent is not None:
            _require_text(self.parent, "parent")
        if self.length < 0.0:
            raise ValueError("length must be non-negative")
        object.__setattr__(self, "scale", _require_vector(self.scale, "scale", 3))
        object.__setattr__(self, "shear", _require_vector(self.shear, "shear", 3))

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible joint description."""
        return {
            "name": self.name,
            "parent": self.parent,
            "length": self.length,
            "has_animation": self.has_animation,
            "scale": list(self.scale),
            "shear": list(self.shear),
        }


@dataclass(frozen=True)
class SkeletonSnapshot:
    """Pure skeleton snapshot passed from the Maya adapter into the core."""

    root_name: str
    joints: tuple[JointSpec, ...]
    scene_unit: str = "cm"
    up_axis: str = "Y"
    has_animation: bool = False

    def __post_init__(self) -> None:
        _require_text(self.root_name, "root_name")
        if self.scene_unit not in {"mm", "cm", "m", "km", "in", "ft", "yd", "mi"}:
            raise ValueError("scene_unit must be a supported Maya linear unit")
        if self.up_axis not in {"X", "Y", "Z"}:
            raise ValueError("up_axis must be X, Y or Z")
        if any(not isinstance(joint, JointSpec) for joint in self.joints):
            raise TypeError("joints must contain JointSpec values")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible skeleton snapshot."""
        return {
            "root_name": self.root_name,
            "joints": [joint.to_dict() for joint in self.joints],
            "scene_unit": self.scene_unit,
            "up_axis": self.up_axis,
            "has_animation": self.has_animation,
        }


@dataclass(frozen=True)
class AnimationConflict:
    """Target channels that already contain keys inside a selected frame range."""

    start_frame: int
    end_frame: int
    joints: tuple[str, ...] = ()
    channels: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if int(self.start_frame) != self.start_frame:
            raise ValueError("start_frame must be an integer")
        if int(self.end_frame) != self.end_frame:
            raise ValueError("end_frame must be an integer")
        if self.start_frame > self.end_frame:
            raise ValueError("start_frame must not be greater than end_frame")
        for field_name in ("joints", "channels"):
            values = tuple(getattr(self, field_name))
            if any(not isinstance(value, str) or not value.strip() for value in values):
                raise ValueError("{} must contain non-empty strings".format(field_name))
            object.__setattr__(self, field_name, tuple(sorted(set(values))))

    @property
    def has_conflict(self) -> bool:
        """Return whether at least one target channel is already keyed."""
        return bool(self.channels)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible animation conflict report."""
        return {
            "start_frame": int(self.start_frame),
            "end_frame": int(self.end_frame),
            "joints": list(self.joints),
            "channels": list(self.channels),
            "has_conflict": self.has_conflict,
        }


@dataclass(frozen=True)
class JointTransformSample:
    """Maya joint state converted to the core transform contract at one frame."""

    frame: int
    joint_name: str
    parent: str | None
    world_matrix: tuple[float, ...]
    local_matrix: tuple[float, ...]
    translation: tuple[float, float, float]
    rotation: tuple[float, float, float]
    scale: tuple[float, float, float]
    shear: tuple[float, float, float]
    joint_orient: tuple[float, float, float]
    rotate_axis: tuple[float, float, float]
    rotate_order: str
    has_animation: bool = False

    def __post_init__(self) -> None:
        if int(self.frame) != self.frame:
            raise ValueError("frame must be an integer")
        _require_text(self.joint_name, "joint_name")
        if self.parent is not None:
            _require_text(self.parent, "parent")
        object.__setattr__(
            self,
            "world_matrix",
            _require_vector(self.world_matrix, "world_matrix", 16),
        )
        object.__setattr__(
            self,
            "local_matrix",
            _require_vector(self.local_matrix, "local_matrix", 16),
        )
        for field_name in (
            "translation",
            "rotation",
            "scale",
            "shear",
            "joint_orient",
            "rotate_axis",
        ):
            object.__setattr__(
                self,
                field_name,
                _require_vector(getattr(self, field_name), field_name, 3),
            )
        if self.rotate_order not in {"xyz", "yzx", "zxy", "xzy", "yxz", "zyx"}:
            raise ValueError("rotate_order must be a Maya Euler rotation order")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible sampled joint transform."""
        return {
            "frame": int(self.frame),
            "joint_name": self.joint_name,
            "parent": self.parent,
            "world_matrix": list(self.world_matrix),
            "local_matrix": list(self.local_matrix),
            "translation": list(self.translation),
            "rotation": list(self.rotation),
            "scale": list(self.scale),
            "shear": list(self.shear),
            "joint_orient": list(self.joint_orient),
            "rotate_axis": list(self.rotate_axis),
            "rotate_order": self.rotate_order,
            "has_animation": self.has_animation,
        }


@dataclass(frozen=True)
class MappingEntry:
    """One source-to-target joint mapping and its confidence."""

    source_joint: str
    target_joint: str
    confidence: float
    manual: bool = False
    reason: str = ""

    def __post_init__(self) -> None:
        _require_text(self.source_joint, "source_joint")
        _require_text(self.target_joint, "target_joint")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if self.reason and (not isinstance(self.reason, str) or not self.reason.strip()):
            raise ValueError("reason must be a non-empty string when provided")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible mapping entry."""
        result = {
            "source_joint": self.source_joint,
            "target_joint": self.target_joint,
            "confidence": self.confidence,
            "manual": self.manual,
        }
        if self.reason:
            result["reason"] = self.reason
        return result


@dataclass(frozen=True)
class MappingSet:
    """A validated collection of source-to-target joint mappings."""

    entries: tuple[MappingEntry, ...]

    def __post_init__(self) -> None:
        if any(not isinstance(entry, MappingEntry) for entry in self.entries):
            raise TypeError("entries must contain MappingEntry values")
        source_names = [entry.source_joint for entry in self.entries]
        target_names = [entry.target_joint for entry in self.entries]
        if len(source_names) != len(set(source_names)):
            raise ValueError("source joints must be unique")
        if len(target_names) != len(set(target_names)):
            raise ValueError("target joints must be unique")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible mapping collection."""
        return {"entries": [entry.to_dict() for entry in self.entries]}


@dataclass(frozen=True)
class ReferencePose:
    """World matrices sampled at one integer reference frame."""

    frame: int
    matrices: Mapping[str, tuple[float, ...]]

    def __post_init__(self) -> None:
        if int(self.frame) != self.frame:
            raise ValueError("frame must be an integer")
        for joint_name, matrix in self.matrices.items():
            _require_text(joint_name, "joint_name")
            if len(matrix) != 16:
                raise ValueError("reference matrices must contain 16 values")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible reference pose."""
        return {"frame": int(self.frame), "matrices": _json_value(dict(self.matrices))}


@dataclass(frozen=True)
class FrameTransform:
    """Per-joint transform written to a calculated frame cache."""

    joint_name: str
    rotation: tuple[float, float, float]
    translation: tuple[float, float, float]

    def __post_init__(self) -> None:
        _require_text(self.joint_name, "joint_name")
        _require_vector(self.rotation, "rotation", 3)
        _require_vector(self.translation, "translation", 3)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible frame transform."""
        return {
            "joint_name": self.joint_name,
            "rotation": list(self.rotation),
            "translation": list(self.translation),
        }


@dataclass(frozen=True)
class CacheFrame:
    """All calculated transforms for one integer animation frame."""

    frame: int
    transforms: tuple[FrameTransform, ...]

    def __post_init__(self) -> None:
        if int(self.frame) != self.frame:
            raise ValueError("frame must be an integer")
        if any(not isinstance(item, FrameTransform) for item in self.transforms):
            raise TypeError("transforms must contain FrameTransform values")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible cache frame."""
        return {
            "frame": int(self.frame),
            "transforms": [transform.to_dict() for transform in self.transforms],
        }


@dataclass(frozen=True)
class RetargetCache:
    """In-memory frame-by-joint result consumed by preview or baking."""

    frames: tuple[CacheFrame, ...]

    def __post_init__(self) -> None:
        if any(not isinstance(frame, CacheFrame) for frame in self.frames):
            raise TypeError("frames must contain CacheFrame values")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible cache."""
        return {"frames": [frame.to_dict() for frame in self.frames]}


@dataclass(frozen=True)
class TransformContract:
    """The V1 matrix, angle, distance, axis and root-scaling contract."""

    matrix_layout: str = "row-major"
    vector_convention: str = "column-vector"
    angle_unit: str = "radian"
    distance_unit: str = "scene-linear"
    up_axis: str = "Y"
    root_scale_direction: str = "target-over-source"

    def __post_init__(self) -> None:
        expected = {
            "matrix_layout": "row-major",
            "vector_convention": "column-vector",
            "angle_unit": "radian",
            "distance_unit": "scene-linear",
            "up_axis": "Y",
            "root_scale_direction": "target-over-source",
        }
        for field_name, expected_value in expected.items():
            if getattr(self, field_name) != expected_value:
                raise ValueError("{} must be {}".format(field_name, expected_value))

    def to_dict(self) -> dict[str, str]:
        """Return the immutable transform contract."""
        return {
            "matrix_layout": self.matrix_layout,
            "vector_convention": self.vector_convention,
            "angle_unit": self.angle_unit,
            "distance_unit": self.distance_unit,
            "up_axis": self.up_axis,
            "root_scale_direction": self.root_scale_direction,
        }


@dataclass(frozen=True)
class OffsetSettings:
    """Versioned post-processing offsets used by templates and jobs."""

    version: int = 1
    knee_twist: Mapping[str, float] = field(default_factory=dict)
    elbow_twist: Mapping[str, float] = field(default_factory=dict)
    shoulder_offset: tuple[float, float, float] = (0.0, 0.0, 0.0)
    hip_offset: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        if self.version != 1:
            raise ValueError("version must be 1")
        _require_vector(self.shoulder_offset, "shoulder_offset", 3)
        _require_vector(self.hip_offset, "hip_offset", 3)
        _ensure_json_serializable(self.knee_twist)
        _ensure_json_serializable(self.elbow_twist)

    def to_dict(self) -> dict[str, Any]:
        """Return versioned JSON-compatible offsets."""
        return {
            "version": self.version,
            "knee_twist": _json_value(dict(self.knee_twist)),
            "elbow_twist": _json_value(dict(self.elbow_twist)),
            "shoulder_offset": list(self.shoulder_offset),
            "hip_offset": list(self.hip_offset),
        }


@dataclass(frozen=True)
class JobResult:
    """Pure task output containing cache, diagnostics and cancellation state."""

    cache: RetargetCache | None
    diagnostics: tuple[Diagnostic, ...] = ()
    cancelled: bool = False

    def __post_init__(self) -> None:
        if self.cache is not None and not isinstance(self.cache, RetargetCache):
            raise TypeError("cache must be a RetargetCache or None")
        if any(not isinstance(item, Diagnostic) for item in self.diagnostics):
            raise TypeError("diagnostics must contain Diagnostic values")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible task result."""
        return {
            "cache": self.cache.to_dict() if self.cache else None,
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "cancelled": self.cancelled,
        }
