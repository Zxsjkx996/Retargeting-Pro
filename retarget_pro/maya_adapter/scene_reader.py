"""Read Maya skeletons into the pure data contracts used by the core."""

from __future__ import annotations

import math
from contextlib import contextmanager
from typing import Callable, Iterator, Sequence

import maya.cmds as cmds

from retarget_pro.core.types import (
    Diagnostic,
    JointSpec,
    JointTransformSample,
    ReferencePose,
    SkeletonSnapshot,
)


_ROTATE_ORDERS = ("xyz", "yzx", "zxy", "xzy", "yxz", "zyx")


class SceneReaderError(RuntimeError):
    """Raised when Maya scene data cannot be converted to the core contract."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


class SceneReadCancelled(SceneReaderError):
    """Raised when a caller cancels a multi-skeleton sampling operation."""


def _error(
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> SceneReaderError:
    return SceneReaderError(Diagnostic.blocking(code, message, details or {}))


def _cancelled() -> SceneReadCancelled:
    return SceneReadCancelled(
        Diagnostic.info(
            "SCENE_READ_CANCELLED",
            "Scene sampling was cancelled.",
        )
    )


def _validate_frame(frame: int) -> int:
    if isinstance(frame, bool) or int(frame) != frame:
        raise _error(
            "INVALID_SAMPLE_FRAME",
            "Reference frames must be integer values.",
            {"frame": frame},
        )
    return int(frame)


def _resolve_joint(joint_name: str) -> str:
    if not isinstance(joint_name, str) or not joint_name.strip():
        raise _error(
            "INVALID_JOINT_NAME",
            "Joint name must be a non-empty string.",
        )
    matches = cmds.ls(joint_name, type="joint", long=True) or []
    if not matches:
        raise _error(
            "JOINT_NOT_FOUND",
            "Joint does not exist in the current Maya scene.",
            {"joint_name": joint_name},
        )
    if len(matches) != 1:
        raise _error(
            "AMBIGUOUS_JOINT_NAME",
            "Joint name resolves to more than one Maya node.",
            {"joint_name": joint_name, "matches": sorted(matches)},
        )
    return matches[0]


def _joint_parent(joint_name: str) -> str | None:
    parents = cmds.listRelatives(joint_name, parent=True, type="joint", fullPath=True) or []
    return parents[0] if parents else None


def _joint_hierarchy(root_name: str) -> tuple[str, ...]:
    result: list[str] = []

    def visit(joint_name: str) -> None:
        result.append(joint_name)
        children = cmds.listRelatives(
            joint_name,
            children=True,
            type="joint",
            fullPath=True,
        ) or []
        for child in children:
            visit(child)

    visit(root_name)
    return tuple(result)


def _has_animation(joint_name: str) -> bool:
    return bool(cmds.keyframe(joint_name, query=True, keyframeCount=True) or 0)


def _vector_attribute(joint_name: str, attribute: str) -> tuple[float, float, float]:
    value = cmds.getAttr("{}.{}".format(joint_name, attribute))
    if not value or len(value[0]) != 3:
        raise _error(
            "INVALID_JOINT_ATTRIBUTE",
            "Maya joint vector attribute could not be read.",
            {"joint_name": joint_name, "attribute": attribute},
        )
    return tuple(float(component) for component in value[0])


def _to_core_matrix(matrix: Sequence[float]) -> tuple[float, ...]:
    if len(matrix) != 16:
        raise _error(
            "INVALID_MAYA_MATRIX",
            "Maya did not return a 4x4 transform matrix.",
            {"value_count": len(matrix)},
        )
    values = tuple(float(value) for value in matrix)
    return tuple(values[column * 4 + row] for row in range(4) for column in range(4))


def _joint_matrix(joint_name: str, world_space: bool) -> tuple[float, ...]:
    if world_space:
        matrix = cmds.xform(joint_name, query=True, matrix=True, worldSpace=True)
    else:
        matrix = cmds.xform(joint_name, query=True, matrix=True, objectSpace=True)
    return _to_core_matrix(matrix)


def _scene_unit() -> str:
    unit = str(cmds.currentUnit(query=True, linear=True))
    supported = {"mm", "cm", "m", "km", "in", "ft", "yd", "mi"}
    if unit not in supported:
        raise _error(
            "UNSUPPORTED_SCENE_UNIT",
            "Maya scene uses an unsupported linear unit.",
            {"scene_unit": unit},
        )
    return unit


def _scene_up_axis() -> str:
    axis = str(cmds.upAxis(query=True, axis=True)).upper()
    if axis not in {"X", "Y", "Z"}:
        raise _error(
            "INVALID_UP_AXIS",
            "Maya returned an unknown up axis.",
            {"up_axis": axis},
        )
    return axis


@contextmanager
def preserved_current_time() -> Iterator[None]:
    """Restore Maya's current time after successful, failed or cancelled sampling."""
    original_time = float(cmds.currentTime(query=True))
    try:
        yield
    finally:
        cmds.currentTime(original_time, edit=True)


def read_skeleton(root_name: str) -> SkeletonSnapshot:
    """Read one Maya joint hierarchy without changing the current scene time."""
    root = _resolve_joint(root_name)
    parent = _joint_parent(root)
    if parent is not None:
        raise _error(
            "JOINT_IS_NOT_SKELETON_ROOT",
            "Selected joint has a joint parent and is not a skeleton root.",
            {"joint_name": root, "parent": parent},
        )

    joints: list[JointSpec] = []
    for joint_name in _joint_hierarchy(root):
        translation = _vector_attribute(joint_name, "translate")
        parent_name = _joint_parent(joint_name)
        joints.append(
            JointSpec(
                name=joint_name,
                parent=parent_name,
                length=(
                    math.sqrt(sum(component * component for component in translation))
                    if parent_name is not None
                    else 0.0
                ),
                has_animation=_has_animation(joint_name),
                scale=_vector_attribute(joint_name, "scale"),
                shear=_vector_attribute(joint_name, "shear"),
            )
        )
    return SkeletonSnapshot(
        root_name=root,
        joints=tuple(joints),
        scene_unit=_scene_unit(),
        up_axis=_scene_up_axis(),
        has_animation=any(joint.has_animation for joint in joints),
    )


def scan_skeletons() -> tuple[SkeletonSnapshot, ...]:
    """Return every top-level joint hierarchy in deterministic DAG-path order."""
    roots = [
        joint_name
        for joint_name in (cmds.ls(type="joint", long=True) or [])
        if _joint_parent(joint_name) is None
    ]
    return tuple(read_skeleton(root_name) for root_name in sorted(roots))


def _sample_joint(joint_name: str, frame: int) -> JointTransformSample:
    rotation = _vector_attribute(joint_name, "rotate")
    joint_orient = _vector_attribute(joint_name, "jointOrient")
    rotate_axis = _vector_attribute(joint_name, "rotateAxis")
    rotate_order_index = int(cmds.getAttr("{}.rotateOrder".format(joint_name)))
    if not 0 <= rotate_order_index < len(_ROTATE_ORDERS):
        raise _error(
            "INVALID_ROTATE_ORDER",
            "Maya joint has an unknown rotate order.",
            {"joint_name": joint_name, "rotate_order": rotate_order_index},
        )
    return JointTransformSample(
        frame=frame,
        joint_name=joint_name,
        parent=_joint_parent(joint_name),
        world_matrix=_joint_matrix(joint_name, world_space=True),
        local_matrix=_joint_matrix(joint_name, world_space=False),
        translation=_vector_attribute(joint_name, "translate"),
        rotation=tuple(math.radians(value) for value in rotation),
        scale=_vector_attribute(joint_name, "scale"),
        shear=_vector_attribute(joint_name, "shear"),
        joint_orient=tuple(math.radians(value) for value in joint_orient),
        rotate_axis=tuple(math.radians(value) for value in rotate_axis),
        rotate_order=_ROTATE_ORDERS[rotate_order_index],
        has_animation=_has_animation(joint_name),
    )


def _sample_at_current_time(root_name: str, frame: int) -> tuple[JointTransformSample, ...]:
    cmds.currentTime(frame, edit=True)
    return tuple(_sample_joint(joint_name, frame) for joint_name in _joint_hierarchy(root_name))


def sample_joint_transforms(
    root_name: str,
    frame: int,
) -> tuple[JointTransformSample, ...]:
    """Sample a hierarchy at one integer frame and restore Maya's current time."""
    root = _resolve_joint(root_name)
    sample_frame = _validate_frame(frame)
    with preserved_current_time():
        return _sample_at_current_time(root, sample_frame)


def sample_reference_pose(root_name: str, frame: int) -> ReferencePose:
    """Sample world matrices for one skeleton reference frame."""
    sample_frame = _validate_frame(frame)
    samples = sample_joint_transforms(root_name, sample_frame)
    return ReferencePose(
        frame=sample_frame,
        matrices={sample.joint_name: sample.world_matrix for sample in samples},
    )


def sample_reference_poses(
    source_root: str,
    source_frame: int,
    target_root: str,
    target_frame: int,
    cancel_requested: Callable[[], bool] | None = None,
) -> tuple[ReferencePose, ReferencePose]:
    """Sample independent source and target frames with one time restoration boundary."""
    source = _resolve_joint(source_root)
    target = _resolve_joint(target_root)
    source_sample_frame = _validate_frame(source_frame)
    target_sample_frame = _validate_frame(target_frame)

    with preserved_current_time():
        if cancel_requested is not None and cancel_requested():
            raise _cancelled()
        source_samples = _sample_at_current_time(source, source_sample_frame)
        if cancel_requested is not None and cancel_requested():
            raise _cancelled()
        target_samples = _sample_at_current_time(target, target_sample_frame)
        if cancel_requested is not None and cancel_requested():
            raise _cancelled()

    source_pose = ReferencePose(
        frame=source_sample_frame,
        matrices={sample.joint_name: sample.world_matrix for sample in source_samples},
    )
    target_pose = ReferencePose(
        frame=target_sample_frame,
        matrices={sample.joint_name: sample.world_matrix for sample in target_samples},
    )
    return source_pose, target_pose
