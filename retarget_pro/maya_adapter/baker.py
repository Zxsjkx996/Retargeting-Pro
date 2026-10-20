"""Maya-side atomic baking of a calculated retarget cache."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Sequence

import maya.cmds as cmds

from retarget_pro.core.types import (
    CacheFrame,
    Diagnostic,
    FrameTransform,
    ProgressEvent,
    ProgressStage,
    RetargetCache,
)
from retarget_pro.maya_adapter import selection


class BakeError(RuntimeError):
    """Raised when a bake cannot be completed without leaving partial output."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class BakeResult:
    """Summary of one successful atomic bake."""

    start_frame: int
    end_frame: int
    frames_written: int
    joints_written: int
    euler_filtered: bool


def _error(
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> BakeError:
    return BakeError(Diagnostic.blocking(code, message, details or {}))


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


def _cache_frames(
    cache: RetargetCache,
    frame_range: tuple[int, int] | None,
) -> tuple[tuple[CacheFrame, ...], int, int]:
    if not isinstance(cache, RetargetCache):
        raise TypeError("cache must be a RetargetCache")
    if not cache.frames:
        raise _error("EMPTY_CACHE", "Cannot bake an empty retarget cache.")
    ordered = tuple(sorted(cache.frames, key=lambda item: item.frame))
    if frame_range is None:
        start, end = ordered[0].frame, ordered[-1].frame
    else:
        start, end = _validate_frame_range(*frame_range)
    frames = tuple(item for item in ordered if start <= item.frame <= end)
    if not frames:
        raise _error(
            "EMPTY_CACHE_RANGE",
            "The selected frame range contains no cached frames.",
            {"start_frame": start, "end_frame": end},
        )
    return frames, start, end


def _target_joints(frames: Sequence[CacheFrame]) -> tuple[str, ...]:
    names = {
        transform.joint_name
        for frame in frames
        for transform in frame.transforms
    }
    return tuple(sorted(names))


def _written_attributes(joint_name: str, root_joint: str | None) -> tuple[str, ...]:
    attributes = ["rotateX", "rotateY", "rotateZ"]
    if root_joint and joint_name == root_joint:
        attributes.extend(("translateX", "translateY", "translateZ"))
    return tuple(attributes)


def _clear_written_keys(
    joints: Sequence[str],
    root_joint: str | None,
    start_frame: int,
    end_frame: int,
) -> None:
    for joint_name in joints:
        cmds.cutKey(
            joint_name,
            attribute=list(_written_attributes(joint_name, root_joint)),
            time=(start_frame, end_frame),
            clear=True,
        )


def _set_transform(frame: int, transform: FrameTransform, root_joint: str | None) -> None:
    if not cmds.objExists(transform.joint_name):
        raise _error(
            "BAKE_JOINT_NOT_FOUND",
            "Bake target joint does not exist.",
            {"joint_name": transform.joint_name, "frame": frame},
        )
    rotation = tuple(math.degrees(value) for value in transform.rotation)
    for attribute, value in zip(("rotateX", "rotateY", "rotateZ"), rotation):
        cmds.setKeyframe(transform.joint_name, attribute=attribute, time=frame, value=value)
    if root_joint and transform.joint_name == root_joint:
        for attribute, value in zip(
            ("translateX", "translateY", "translateZ"), transform.translation
        ):
            cmds.setKeyframe(transform.joint_name, attribute=attribute, time=frame, value=value)


def _rotation_curves(
    joints: Sequence[str],
    start_frame: int,
    end_frame: int,
) -> tuple[str, ...]:
    curves: set[str] = set()
    for joint_name in joints:
        names = cmds.keyframe(
            joint_name,
            query=True,
            name=True,
            attribute=["rotateX", "rotateY", "rotateZ"],
            time=(start_frame, end_frame),
        ) or []
        curves.update(str(name) for name in names)
    return tuple(sorted(curves))


def _capture_key_state(
    joints: Sequence[str],
    root_joint: str | None,
) -> dict[tuple[str, str], tuple[tuple[float, float], ...]]:
    state: dict[tuple[str, str], tuple[tuple[float, float], ...]] = {}
    for joint_name in joints:
        for attribute in _written_attributes(joint_name, root_joint):
            times = cmds.keyframe(
                joint_name, query=True, attribute=attribute, timeChange=True
            ) or []
            values = cmds.keyframe(
                joint_name, query=True, attribute=attribute, valueChange=True
            ) or []
            state[(joint_name, attribute)] = tuple(
                (float(time), float(value)) for time, value in zip(times, values)
            )
    return state


def _key_state_matches(
    state: dict[tuple[str, str], tuple[tuple[float, float], ...]],
) -> bool:
    for (joint_name, attribute), expected in state.items():
        times = cmds.keyframe(joint_name, query=True, attribute=attribute, timeChange=True) or []
        values = cmds.keyframe(joint_name, query=True, attribute=attribute, valueChange=True) or []
        actual = tuple((float(time), float(value)) for time, value in zip(times, values))
        if actual != expected:
            return False
    return True


def _rollback(
    state: dict[tuple[str, str], tuple[tuple[float, float], ...]],
) -> None:
    """Undo until the written channels match their pre-bake snapshot.

    Maya can expose the closing of a failed undo chunk as a no-op entry in standalone mode, so a
    single ``undo`` is not sufficient on every Maya 2026 command path.  The snapshot check keeps
    the retry bounded and prevents undoing an unrelated user command once the target is restored.
    """
    for _ in range(8):
        if _key_state_matches(state):
            return
        cmds.undo()
    if not _key_state_matches(state):
        raise _error(
            "BAKE_ROLLBACK_FAILED",
            "Bake failed and Maya could not roll back the partial result.",
        )


def _filter_euler(curves: Sequence[str], start_frame: int, end_frame: int) -> bool:
    if not curves:
        return False
    # Maya's filterCurve command has no time flag in Maya 2026.  The curves are already
    # restricted to the channels written by this bake; filtering them does not create keys.
    cmds.filterCurve(list(curves), filter="euler")
    return True


def _emit_progress(
    callback: Callable[[ProgressEvent], None] | None,
    event: ProgressEvent,
) -> None:
    if callback is None:
        return
    try:
        callback(event)
    except Exception as exc:
        raise _error("BAKE_PROGRESS_CALLBACK_FAILED", str(exc)) from exc


def bake_cache(
    cache: RetargetCache,
    *,
    root_joint: str | None = None,
    frame_range: tuple[int, int] | None = None,
    replace_existing: bool = False,
    root_keyframes: Sequence[int] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    progress_callback: Callable[[ProgressEvent], None] | None = None,
) -> BakeResult:
    """Atomically write a cache to Maya and Euler-filter its rotation curves.

    Existing target keys block by default.  With ``replace_existing=True`` only the written
    channels inside the selected frame range are cleared; keys outside that range are retained.
    When ``root_keyframes`` is supplied, only those frames receive Root rotation/translation
    keys; all non-Root joints continue to receive keys on every cached frame.
    Any exception, including cancellation, closes and undoes the current chunk.
    """
    frames, start_frame, end_frame = _cache_frames(cache, frame_range)
    if root_keyframes is None:
        root_frame_set: frozenset[int] | None = None
    else:
        requested_root_frames = tuple(root_keyframes)
        try:
            if any(
                isinstance(frame, bool) or int(frame) != frame
                for frame in requested_root_frames
            ):
                raise ValueError("non-integer frame")
            root_frame_set = frozenset(int(frame) for frame in requested_root_frames)
        except (TypeError, ValueError, OverflowError) as exc:
            raise _error(
                "INVALID_ROOT_KEYFRAMES",
                "Root keyframes must be integer frame values.",
            ) from exc
    joints = _target_joints(frames)
    if not joints:
        raise _error("EMPTY_CACHE", "Cannot bake a cache without target transforms.")

    # Check every mapped joint independently so the adapter does not need to infer a hierarchy
    # root from a cache that may intentionally contain only a subset of target joints.
    try:
        for joint_name in joints:
            selection.require_target_animation_clear(
                joint_name,
                start_frame,
                end_frame,
                replace_existing=replace_existing,
                joint_names=(joint_name,),
            )
    except selection.SelectionAdapterError as exc:
        raise BakeError(exc.diagnostic) from exc

    original_key_state = _capture_key_state(joints, root_joint)

    chunk_open = False
    mutated = False
    try:
        cmds.undoInfo(openChunk=True, chunkName="Retarget Pro Bake")
        chunk_open = True
        _emit_progress(
            progress_callback,
            ProgressEvent(ProgressStage.BAKING, 0, len(frames), "Bake started."),
        )
        if replace_existing:
            _clear_written_keys(joints, root_joint, start_frame, end_frame)
        for index, cache_frame in enumerate(frames):
            if cancel_check is not None and cancel_check():
                raise _error(
                    "BAKE_CANCELLED",
                    "Bake was cancelled before completion.",
                    {"frame": cache_frame.frame},
                )
            for transform in cache_frame.transforms:
                if (
                    root_joint
                    and transform.joint_name == root_joint
                    and root_frame_set is not None
                    and cache_frame.frame not in root_frame_set
                ):
                    continue
                # Mark before the call because Maya may create some channels before a later
                # channel in the same transform raises.
                mutated = True
                _set_transform(cache_frame.frame, transform, root_joint)
            _emit_progress(
                progress_callback,
                ProgressEvent(
                    ProgressStage.BAKING,
                    index + 1,
                    len(frames),
                    "Baked frame {}.".format(cache_frame.frame),
                ),
            )
        if cancel_check is not None and cancel_check():
            raise _error("BAKE_CANCELLED", "Bake was cancelled before Euler filtering.")
        curves = _rotation_curves(joints, start_frame, end_frame)
        euler_filtered = _filter_euler(curves, start_frame, end_frame)
        _emit_progress(
            progress_callback,
            ProgressEvent(
                ProgressStage.BAKING,
                len(frames),
                len(frames),
                "Bake complete; Euler filter applied." if euler_filtered else "Bake complete.",
                cancellable=False,
            ),
        )
    except BakeError:
        if chunk_open:
            cmds.undoInfo(closeChunk=True)
            chunk_open = False
        if mutated:
            _rollback(original_key_state)
        raise
    except Exception as exc:
        if chunk_open:
            cmds.undoInfo(closeChunk=True)
            chunk_open = False
        if mutated:
            try:
                _rollback(original_key_state)
            except Exception as undo_exc:
                raise _error(
                    "BAKE_ROLLBACK_FAILED",
                    "Bake failed and Maya could not roll back the partial result.",
                    {"reason": str(exc), "rollback_reason": str(undo_exc)},
                ) from undo_exc
        raise _error(
            "BAKE_FAILED",
            "Could not bake the retarget cache.",
            {"reason": str(exc)},
        ) from exc
    finally:
        if chunk_open:
            cmds.undoInfo(closeChunk=True)

    return BakeResult(
        start_frame=start_frame,
        end_frame=end_frame,
        frames_written=len(frames),
        joints_written=len(joints),
        euler_filtered=euler_filtered,
    )
