"""Import parsed BVH documents into a Maya joint hierarchy."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import maya.cmds as cmds

from retarget_pro.core.bvh import BvhDocument, BvhError, load_bvh
from retarget_pro.core.types import Diagnostic


class BvhImportError(RuntimeError):
    """Raised when a BVH document cannot be imported into the current scene."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class BvhImportResult:
    """Pure summary of one successful BVH import."""

    root_joint: str
    joints: tuple[str, ...]
    frame_count: int
    frame_time: float
    start_frame: int

    @property
    def end_frame(self) -> int:
        """Return the last integer frame written by the import."""
        return self.start_frame + self.frame_count - 1


def _error(code: str, message: str, details: Mapping[str, object] | None = None) -> BvhImportError:
    return BvhImportError(Diagnostic.blocking(code, message, details or {}))


def _validate_start_frame(start_frame: int) -> int:
    if isinstance(start_frame, bool) or int(start_frame) != start_frame:
        raise _error("BVH_INVALID_START_FRAME", "BVH start frame must be an integer.", {"start_frame": start_frame})
    return int(start_frame)


def _resolve_document(document_or_path: BvhDocument | str | Path) -> BvhDocument:
    if isinstance(document_or_path, BvhDocument):
        return document_or_path
    if isinstance(document_or_path, (str, Path)):
        try:
            return load_bvh(document_or_path)
        except BvhError as exc:
            raise BvhImportError(exc.diagnostic) from exc
    raise _error(
        "BVH_INPUT_INVALID",
        "BVH import requires a BvhDocument or a .bvh path.",
        {"input_type": type(document_or_path).__name__},
    )


def _time_unit_for_frame_time(frame_time: float) -> str | None:
    known_units = {
        1.0 / 15.0: "15fps",
        1.0 / 24.0: "film",
        1.0 / 25.0: "pal",
        1.0 / 30.0: "30fps",
        1.0 / 48.0: "48fps",
        1.0 / 50.0: "ntscf",
        1.0 / 60.0: "60fps",
        1.0 / 120.0: "120fps",
    }
    for known_time, unit in known_units.items():
        if math.isclose(frame_time, known_time, rel_tol=1e-5, abs_tol=1e-7):
            return unit
    return None


def _qualified_name(name: str, namespace: str | None) -> str:
    if namespace:
        return "{}:{}".format(namespace.rstrip(":"), name)
    return name


def _create_hierarchy(document: BvhDocument, namespace: str | None) -> tuple[dict[str, str], tuple[str, ...]]:
    nodes: dict[str, str] = {}
    ordered: list[str] = []
    for joint in document.joints:
        parent = nodes.get(joint.parent) if joint.parent else None
        try:
            node = cmds.createNode(
                "joint",
                name=_qualified_name(joint.name, namespace),
                parent=parent,
            )
            if parent is None:
                cmds.setAttr("{}.translate".format(node), *joint.offset, type="double3")
            else:
                cmds.setAttr("{}.translate".format(node), *joint.offset, type="double3")
        except Exception as exc:
            raise _error(
                "BVH_JOINT_CREATE_FAILED",
                "Maya joint hierarchy could not be created.",
                {"joint": joint.name, "reason": str(exc)},
            ) from exc
        nodes[joint.name] = node
        ordered.append(node)
    return nodes, tuple(ordered)


def _write_motion(
    document: BvhDocument,
    nodes: Mapping[str, str],
    start_frame: int,
) -> None:
    for frame_index, values in enumerate(document.motion):
        frame = start_frame + frame_index
        cursor = 0
        for joint in document.joints:
            node = nodes[joint.name]
            for channel in joint.channels:
                value = float(values[cursor])
                cursor += 1
                if channel.endswith("position"):
                    axis_index = "XYZ".index(channel[0].upper())
                    attribute = "translate{}".format(channel[0].upper())
                    if joint.is_root:
                        value += joint.offset[axis_index]
                else:
                    attribute = "rotate{}".format(channel[0].upper())
                try:
                    cmds.setAttr("{}.{}".format(node, attribute), value)
                    cmds.setKeyframe(node, attribute=attribute, time=frame, value=value)
                except Exception as exc:
                    raise _error(
                        "BVH_KEYFRAME_WRITE_FAILED",
                        "Maya could not write a BVH motion channel.",
                        {"joint": joint.name, "channel": channel, "frame": frame, "reason": str(exc)},
                    ) from exc


def import_bvh(
    document_or_path: BvhDocument | str | Path,
    *,
    namespace: str | None = None,
    start_frame: int = 1,
) -> BvhImportResult:
    """Create a Maya hierarchy and key every channel in a BVH motion."""
    document = _resolve_document(document_or_path)
    frame = _validate_start_frame(start_frame)
    if namespace is not None and (not isinstance(namespace, str) or not namespace.strip()):
        raise _error("BVH_NAMESPACE_INVALID", "BVH namespace must be non-empty when provided.")

    original_time = float(cmds.currentTime(query=True))
    original_unit = str(cmds.currentUnit(query=True, time=True))
    created_root: str | None = None
    try:
        if namespace:
            if not cmds.namespace(exists=namespace):
                cmds.namespace(add=namespace)
        nodes, ordered = _create_hierarchy(document, namespace)
        created_root = nodes[document.root_name]
        _write_motion(document, nodes, frame)
        return BvhImportResult(
            root_joint=created_root,
            joints=ordered,
            frame_count=document.frame_count,
            frame_time=document.frame_time,
            start_frame=frame,
        )
    except BvhImportError:
        if created_root and cmds.objExists(created_root):
            cmds.delete(created_root)
        raise
    except Exception as exc:
        if created_root and cmds.objExists(created_root):
            cmds.delete(created_root)
        raise _error("BVH_IMPORT_FAILED", "BVH import failed.", {"reason": str(exc)}) from exc
    finally:
        try:
            cmds.currentUnit(time=original_unit)
        finally:
            cmds.currentTime(original_time, edit=True)
