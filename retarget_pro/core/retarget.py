"""Pure reference-pose matrix retargeting for sampled joint transforms."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import math
from typing import Any

from . import math3d
from .types import (
    CacheFrame,
    Diagnostic,
    FrameTransform,
    JointTransformSample,
    MappingSet,
    ReferencePose,
    RetargetCache,
)


class RetargetError(ValueError):
    """Raised when a pure retargeting input cannot satisfy the V1 contract."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(code: str, message: str, details: Mapping[str, Any] | None = None) -> RetargetError:
    return RetargetError(Diagnostic.blocking(code, message, details or {}))


def _pose_matrices(
    pose: ReferencePose | Mapping[str, Sequence[float]],
) -> Mapping[str, Sequence[float]]:
    if isinstance(pose, ReferencePose):
        return pose.matrices
    if not isinstance(pose, Mapping):
        raise _error("INVALID_REFERENCE_POSE", "Reference pose must be a ReferencePose or mapping.")
    return pose


def _current_matrix(value: Sequence[float] | JointTransformSample) -> Sequence[float]:
    if isinstance(value, JointTransformSample):
        return value.world_matrix
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise _error(
            "INVALID_CURRENT_TRANSFORM",
            "Current joint transform must be a 4x4 matrix or JointTransformSample.",
        )
    return value


def _frame_number(frame: int | float) -> int:
    if int(frame) != frame:
        raise _error(
            "NON_INTEGER_FRAME",
            "Retarget frames must use integer frame numbers.",
            {"frame": frame},
        )
    return int(frame)


def _matrix_translation(matrix: Sequence[float]) -> tuple[float, float, float]:
    values = math3d.validate_matrix(matrix)
    return (values[3], values[7], values[11])


def retarget_joint_matrix(
    source_reference: Sequence[float],
    source_current: Sequence[float],
    target_reference: Sequence[float],
) -> math3d.Matrix4:
    """Map one source world matrix into the target reference pose.

    The operation is ``target_reference * inverse(source_reference) *
    source_current``. All matrices use the row-major, column-vector contract.
    """
    try:
        return math3d.apply_reference_delta(
            source_reference,
            source_current,
            target_reference,
        )
    except math3d.Math3DError as exc:
        raise RetargetError(exc.diagnostic) from exc


def retarget_joint_rotation(
    source_reference: Sequence[float],
    source_current: Sequence[float],
    target_reference: Sequence[float],
    rotate_order: str = "xyz",
) -> tuple[float, float, float]:
    """Return the target Euler rotation for one mapped joint in radians."""
    mapped = retarget_joint_matrix(source_reference, source_current, target_reference)
    try:
        return math3d.matrix_to_euler(mapped, order=rotate_order)
    except math3d.Math3DError as exc:
        raise RetargetError(exc.diagnostic) from exc


def retarget_joint_transform(
    source_joint: str,
    target_joint: str,
    source_reference: Sequence[float],
    source_current: Sequence[float],
    target_reference: Sequence[float],
    *,
    is_root: bool = False,
    rotate_order: str = "xyz",
) -> FrameTransform:
    """Build one cached transform, omitting non-Root local translation.

    Root translation is retained for the later V1-12 scale/origin pass. For
    every non-Root joint the translation is explicitly zero, even when the
    sampled source matrix contains animated world translation.
    """
    if not isinstance(source_joint, str) or not source_joint.strip():
        raise _error("INVALID_SOURCE_JOINT", "source_joint must be a non-empty string.")
    if not isinstance(target_joint, str) or not target_joint.strip():
        raise _error("INVALID_TARGET_JOINT", "target_joint must be a non-empty string.")
    mapped = retarget_joint_matrix(source_reference, source_current, target_reference)
    try:
        rotation = math3d.matrix_to_euler(mapped, order=rotate_order)
    except math3d.Math3DError as exc:
        raise RetargetError(exc.diagnostic) from exc
    translation = _matrix_translation(mapped) if is_root else (0.0, 0.0, 0.0)
    return FrameTransform(
        joint_name=target_joint,
        rotation=rotation,
        translation=translation,
    )


def retarget_frame(
    frame: int,
    source_current: Mapping[str, Sequence[float] | JointTransformSample],
    source_reference: ReferencePose | Mapping[str, Sequence[float]],
    target_reference: ReferencePose | Mapping[str, Sequence[float]],
    mapping: MappingSet,
    *,
    root_joint: str | None = None,
    rotate_orders: Mapping[str, str] | None = None,
) -> CacheFrame:
    """Retarget one sampled frame according to a validated mapping set."""
    frame_number = _frame_number(frame)
    if not isinstance(mapping, MappingSet):
        raise TypeError("mapping must be a MappingSet")
    if not isinstance(source_current, Mapping):
        raise TypeError("source_current must be a mapping of joint names to matrices")
    source_refs = _pose_matrices(source_reference)
    target_refs = _pose_matrices(target_reference)
    orders = rotate_orders or {}
    transforms: list[FrameTransform] = []
    for entry in mapping.entries:
        if entry.source_joint not in source_refs:
            raise _error(
                "MISSING_SOURCE_REFERENCE_MATRIX",
                "Source reference pose does not contain a mapped joint.",
                {"joint": entry.source_joint, "frame": frame_number},
            )
        if entry.target_joint not in target_refs:
            raise _error(
                "MISSING_TARGET_REFERENCE_MATRIX",
                "Target reference pose does not contain a mapped joint.",
                {"joint": entry.target_joint, "frame": frame_number},
            )
        if entry.source_joint not in source_current:
            raise _error(
                "MISSING_SOURCE_CURRENT_MATRIX",
                "Source frame does not contain a mapped joint.",
                {"joint": entry.source_joint, "frame": frame_number},
            )
        transforms.append(
            retarget_joint_transform(
                entry.source_joint,
                entry.target_joint,
                source_refs[entry.source_joint],
                _current_matrix(source_current[entry.source_joint]),
                target_refs[entry.target_joint],
                is_root=entry.source_joint == root_joint or entry.target_joint == root_joint,
                rotate_order=orders.get(entry.target_joint, "xyz"),
            )
        )
    return CacheFrame(frame=frame_number, transforms=tuple(transforms))


def retarget_frames(
    source_frames: Mapping[int, Mapping[str, Sequence[float] | JointTransformSample]]
    | Iterable[tuple[int, Mapping[str, Sequence[float] | JointTransformSample]]],
    source_reference: ReferencePose | Mapping[str, Sequence[float]],
    target_reference: ReferencePose | Mapping[str, Sequence[float]],
    mapping: MappingSet,
    *,
    root_joint: str | None = None,
    rotate_orders: Mapping[str, str] | None = None,
) -> RetargetCache:
    """Retarget all sampled frames into a deterministic in-memory cache."""
    items = source_frames.items() if isinstance(source_frames, Mapping) else source_frames
    frames = [
        retarget_frame(
            frame,
            current,
            source_reference,
            target_reference,
            mapping,
            root_joint=root_joint,
            rotate_orders=rotate_orders,
        )
        for frame, current in items
    ]
    return RetargetCache(frames=tuple(sorted(frames, key=lambda item: item.frame)))


retarget_single_joint = retarget_joint_transform
retarget_animation = retarget_frames


def _vector3(value: Sequence[float], field_name: str) -> tuple[float, float, float]:
    try:
        value_count = len(value)
    except TypeError as exc:
        raise _error("INVALID_VECTOR", f"{field_name} must contain exactly 3 values.") from exc
    if value_count != 3:
        raise _error("INVALID_VECTOR", f"{field_name} must contain exactly 3 values.")
    try:
        result = tuple(float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise _error("INVALID_VECTOR", f"{field_name} values must be numeric.") from exc
    if not all(math.isfinite(item) for item in result):
        raise _error("NON_FINITE_VECTOR", f"{field_name} values must be finite numbers.")
    return result  # type: ignore[return-value]


def reference_height(
    hips_position: Sequence[float],
    foot_positions: Sequence[Sequence[float]],
) -> float:
    """Return the mean hips-to-foot distance in current scene units."""
    hips = _vector3(hips_position, "hips_position")
    if not foot_positions:
        raise _error("MISSING_REFERENCE_FEET", "At least one reference foot position is required.")
    distances = []
    for foot_position in foot_positions:
        foot = _vector3(foot_position, "foot_position")
        distances.append(math.sqrt(sum((foot[index] - hips[index]) ** 2 for index in range(3))))
    height = sum(distances) / len(distances)
    if height <= 1e-10:
        raise _error(
            "ZERO_REFERENCE_HEIGHT",
            "Reference hips-to-foot height must be greater than zero.",
        )
    return height


def root_scale_ratio(source_reference_height: float, target_reference_height: float) -> float:
    """Return the fixed V1 Root scale ratio: target height divided by source height."""
    try:
        values = (float(source_reference_height), float(target_reference_height))
    except (TypeError, ValueError) as exc:
        raise _error(
            "INVALID_REFERENCE_HEIGHT",
            "Reference heights must be numeric values.",
        ) from exc
    if not all(math.isfinite(value) for value in values):
        raise _error("NON_FINITE_REFERENCE_HEIGHT", "Reference heights must be finite numbers.")
    if values[0] <= 1e-10 or values[1] <= 1e-10:
        raise _error("ZERO_REFERENCE_HEIGHT", "Reference heights must be greater than zero.")
    return values[1] / values[0]


def scale_root_displacement(
    displacement: Sequence[float],
    ratio: float,
    *,
    preserve_horizontal: bool = True,
) -> math3d.Vector3:
    """Scale a Root displacement, optionally clearing its horizontal components."""
    delta = _vector3(displacement, "displacement")
    scale = float(ratio)
    if not math.isfinite(scale) or scale <= 0.0:
        raise _error("INVALID_ROOT_SCALE", "Root scale ratio must be a positive finite number.")
    scaled = tuple(value * scale for value in delta)
    if not preserve_horizontal:
        scaled = (0.0, scaled[1], 0.0)
    return scaled  # type: ignore[return-value]


def retarget_root_translation(
    source_reference_position: Sequence[float],
    source_current_position: Sequence[float],
    target_reference_position: Sequence[float],
    ratio: float,
    *,
    preserve_horizontal: bool = True,
) -> math3d.Vector3:
    """Map a sampled Root position with V1 height scaling and in-place mode."""
    source_reference = _vector3(source_reference_position, "source_reference_position")
    source_current = _vector3(source_current_position, "source_current_position")
    target_reference = _vector3(target_reference_position, "target_reference_position")
    displacement = tuple(
        source_current[index] - source_reference[index] for index in range(3)
    )
    scaled = scale_root_displacement(
        displacement,
        ratio,
        preserve_horizontal=preserve_horizontal,
    )
    result = tuple(target_reference[index] + scaled[index] for index in range(3))
    return result  # type: ignore[return-value]


def apply_root_motion(
    transform: FrameTransform,
    source_reference_position: Sequence[float],
    source_current_position: Sequence[float],
    target_reference_position: Sequence[float],
    ratio: float,
    *,
    preserve_horizontal: bool = True,
) -> FrameTransform:
    """Replace a cached Root translation while preserving its calculated rotation."""
    if not isinstance(transform, FrameTransform):
        raise TypeError("transform must be a FrameTransform")
    return FrameTransform(
        joint_name=transform.joint_name,
        rotation=transform.rotation,
        translation=retarget_root_translation(
            source_reference_position,
            source_current_position,
            target_reference_position,
            ratio,
            preserve_horizontal=preserve_horizontal,
        ),
    )
