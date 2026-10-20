"""Maya-side source/target selection, visibility, and animation conflict checks."""

from __future__ import annotations

from typing import Sequence

import maya.cmds as cmds

from retarget_pro.core.selection import SkeletonSelection, recommend_skeletons
from retarget_pro.core.types import AnimationConflict, Diagnostic
from retarget_pro.maya_adapter import scene_reader


class SelectionAdapterError(RuntimeError):
    """Raised when a Maya selection operation cannot be completed safely."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> SelectionAdapterError:
    return SelectionAdapterError(Diagnostic.blocking(code, message, details or {}))


def _resolve_joint(root_name: str) -> str:
    matches = cmds.ls(root_name, type="joint", long=True) or []
    if len(matches) != 1:
        code = "JOINT_NOT_FOUND" if not matches else "AMBIGUOUS_JOINT_NAME"
        raise _error(
            code,
            "Selection root must resolve to exactly one Maya joint.",
            {"root_name": root_name, "matches": sorted(matches)},
        )
    return matches[0]


def recommend_scene_skeletons(
    required_valid: dict[str, bool] | None = None,
) -> SkeletonSelection:
    """Scan the current scene and apply the pure source/target ranking rules."""
    snapshots = scene_reader.scan_skeletons()
    return recommend_skeletons(snapshots, required_valid)


def set_skeleton_visibility(root_name: str, visible: bool) -> bool:
    """Set a skeleton root's visibility and return its previous local value."""
    if not isinstance(visible, bool):
        raise TypeError("visible must be a bool")
    root = _resolve_joint(root_name)
    previous = bool(cmds.getAttr("{}.visibility".format(root)))
    cmds.setAttr("{}.visibility".format(root), visible)
    return previous


def hide_source_skeleton(root_name: str) -> bool:
    """Hide a source skeleton without changing its animation curves."""
    return set_skeleton_visibility(root_name, False)


def _validate_frame_range(start_frame: int, end_frame: int) -> tuple[int, int]:
    if isinstance(start_frame, bool) or int(start_frame) != start_frame:
        raise _error("INVALID_FRAME_RANGE", "Frame range values must be integers.")
    if isinstance(end_frame, bool) or int(end_frame) != end_frame:
        raise _error("INVALID_FRAME_RANGE", "Frame range values must be integers.")
    start = int(start_frame)
    end = int(end_frame)
    if start > end:
        raise _error(
            "INVALID_FRAME_RANGE",
            "Frame range start must not be greater than end.",
            {"start_frame": start, "end_frame": end},
        )
    return start, end


def _hierarchy_joints(root: str) -> tuple[str, ...]:
    joints: list[str] = []

    def visit(joint_name: str) -> None:
        joints.append(joint_name)
        children = cmds.listRelatives(
            joint_name,
            children=True,
            type="joint",
            fullPath=True,
        ) or []
        for child in children:
            visit(child)

    visit(root)
    return tuple(joints)


def inspect_target_animation(
    root_name: str,
    start_frame: int,
    end_frame: int,
    joint_names: Sequence[str] | None = None,
) -> AnimationConflict:
    """Report keyed target channels inside an inclusive integer frame range."""
    start, end = _validate_frame_range(start_frame, end_frame)
    root = _resolve_joint(root_name)
    joints = tuple(joint_names) if joint_names is not None else _hierarchy_joints(root)
    channels: set[str] = set()
    conflict_joints: set[str] = set()
    for joint_name in joints:
        resolved = _resolve_joint(joint_name)
        curves = cmds.keyframe(
            resolved,
            query=True,
            name=True,
            time=(start, end),
        ) or []
        for curve in curves:
            destinations = cmds.listConnections(
                curve,
                source=False,
                destination=True,
                plugs=True,
            ) or []
            channel = sorted(destinations)[0] if destinations else str(curve)
            channels.add(channel)
            conflict_joints.add(resolved)
    return AnimationConflict(
        start_frame=start,
        end_frame=end,
        joints=tuple(conflict_joints),
        channels=tuple(channels),
    )


def require_target_animation_clear(
    root_name: str,
    start_frame: int,
    end_frame: int,
    replace_existing: bool = False,
    joint_names: Sequence[str] | None = None,
) -> AnimationConflict:
    """Block by default when target channels are keyed in the selected range."""
    conflict = inspect_target_animation(root_name, start_frame, end_frame, joint_names)
    if conflict.has_conflict and not replace_existing:
        raise _error(
            "TARGET_ANIMATION_CONFLICT",
            "Target animation exists in the selected frame range.",
            conflict.to_dict(),
        )
    return conflict
