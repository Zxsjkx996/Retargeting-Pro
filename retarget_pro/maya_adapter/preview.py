"""Maya-side zero-keyframe preview playback for a calculated core cache."""

from __future__ import annotations

import math
from typing import Callable

import maya.cmds as cmds
try:
    from maya.api import OpenMaya
except ImportError:  # Maya versions with only the API 1.0 module exposed.
    from maya import OpenMaya  # type: ignore[no-redef]

from retarget_pro.core.types import Diagnostic, RetargetCache


class PreviewError(RuntimeError):
    """Raised when Maya cannot create or clean a preview driver."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(code: str, message: str, details: dict[str, object] | None = None) -> PreviewError:
    return PreviewError(Diagnostic.blocking(code, message, details or {}))


class PreviewController:
    """Temporarily apply cache transforms without creating or editing keyframes."""

    def __init__(
        self,
        cache: RetargetCache,
        *,
        root_joint: str | None = None,
        frame_provider: Callable[[], int] | None = None,
    ) -> None:
        if not isinstance(cache, RetargetCache):
            raise TypeError("cache must be a RetargetCache")
        self.cache = cache
        self.root_joint = root_joint
        self._frame_provider = frame_provider or self._current_frame
        self._frames = {frame.frame: frame for frame in cache.frames}
        self._original_values: dict[str, tuple[tuple[float, ...], tuple[float, ...]]] = {}
        self._script_job_id: int | None = None
        self._event_callback_id: int | None = None
        self._active = False

    @property
    def active(self) -> bool:
        """Return whether this controller currently owns a timeChanged callback."""
        return self._active

    @property
    def script_job_id(self) -> int | None:
        """Return the owned Maya scriptJob id, if preview is active."""
        return self._script_job_id

    def start(self) -> None:
        """Start preview playback and immediately apply the current cached frame."""
        self.stop()
        self._active = True
        try:
            self._script_job_id = int(
                cmds.scriptJob(
                    event=["timeChanged", self._on_time_changed],
                    protected=True,
                )
            )
            try:
                self._event_callback_id = int(
                    OpenMaya.MDGMessage.addTimeChangeCallback(self._on_time_changed)
                )
            except Exception:
                try:
                    self._event_callback_id = int(
                        OpenMaya.MEventMessage.addEventCallback(
                            "timeChanged", self._on_time_changed
                        )
                    )
                except Exception:
                    # Some standalone Maya sessions do not expose API time callbacks. The
                    # scriptJob remains a compatible fallback for those sessions and probes.
                    self._event_callback_id = None
            self.apply_current_frame()
        except Exception as exc:
            self._active = False
            event_callback_id = self._event_callback_id
            self._event_callback_id = None
            if event_callback_id is not None:
                try:
                    OpenMaya.MMessage.removeCallback(event_callback_id)
                except Exception:
                    pass
            self._script_job_id = None
            self._restore_original_values()
            if isinstance(exc, PreviewError):
                raise
            raise _error(
                "PREVIEW_START_FAILED",
                "Could not create the Maya preview callback.",
                {"reason": str(exc)},
            ) from exc

    def stop(self) -> None:
        """Kill the callback and restore every attribute changed by preview."""
        script_job_id = self._script_job_id
        self._script_job_id = None
        event_callback_id = self._event_callback_id
        self._event_callback_id = None
        self._active = False
        if event_callback_id is not None:
            try:
                OpenMaya.MMessage.removeCallback(event_callback_id)
            except Exception as exc:
                self._restore_original_values()
                raise _error(
                    "PREVIEW_STOP_FAILED",
                    "Could not remove the Maya timeChanged callback.",
                    {"callback_id": event_callback_id, "reason": str(exc)},
                ) from exc
        if script_job_id is not None:
            try:
                if cmds.scriptJob(exists=script_job_id):
                    cmds.scriptJob(kill=script_job_id, force=True)
            except Exception as exc:
                self._restore_original_values()
                raise _error(
                    "PREVIEW_STOP_FAILED",
                    "Could not remove the Maya preview callback.",
                    {"script_job_id": script_job_id, "reason": str(exc)},
                ) from exc
        self._restore_original_values()

    close = stop

    def apply_current_frame(self) -> None:
        """Apply the cache frame selected by the current Maya time."""
        self.apply_frame(self._frame_provider())

    def apply_frame(self, frame: int) -> None:
        """Apply one integer cache frame without writing keyframes."""
        if not self._active:
            return
        if int(frame) != frame:
            raise _error(
                "PREVIEW_FRAME_INVALID",
                "Preview frame must be an integer.",
                {"frame": frame},
            )
        cache_frame = self._frames.get(int(frame))
        if cache_frame is None:
            return
        for transform in cache_frame.transforms:
            self._capture_original(transform.joint_name)
            rotation = tuple(math.degrees(value) for value in transform.rotation)
            cmds.setAttr(
                "{}.rotate".format(transform.joint_name),
                *rotation,
                type="double3",
            )
            if self.root_joint and transform.joint_name == self.root_joint:
                cmds.setAttr(
                    "{}.translate".format(transform.joint_name),
                    *transform.translation,
                    type="double3",
                )

    def _capture_original(self, joint_name: str) -> None:
        if joint_name in self._original_values:
            return
        if not cmds.objExists(joint_name):
            raise _error(
                "PREVIEW_JOINT_NOT_FOUND",
                "Preview target joint does not exist.",
                {"joint_name": joint_name},
            )
        rotate = tuple(float(value) for value in cmds.getAttr("{}.rotate".format(joint_name))[0])
        translate = tuple(
            float(value) for value in cmds.getAttr("{}.translate".format(joint_name))[0]
        )
        self._original_values[joint_name] = (rotate, translate)

    def _restore_original_values(self) -> None:
        original_values = self._original_values
        self._original_values = {}
        for joint_name, (rotate, translate) in original_values.items():
            try:
                if not cmds.objExists(joint_name):
                    continue
                cmds.setAttr("{}.rotate".format(joint_name), *rotate, type="double3")
                cmds.setAttr("{}.translate".format(joint_name), *translate, type="double3")
            except Exception as exc:
                raise _error(
                    "PREVIEW_RESTORE_FAILED",
                    "Could not restore a previewed joint.",
                    {"joint_name": joint_name, "reason": str(exc)},
                ) from exc

    @staticmethod
    def _current_frame() -> int:
        return int(round(float(cmds.currentTime(query=True))))

    def _on_time_changed(self, *_args: object) -> None:
        """Apply cached transforms without recalculating when Maya's time changes."""
        if self._active:
            self.apply_current_frame()
