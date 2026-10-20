"""Pure-data RetargetJob lifecycle for cached reference-pose retargeting."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .retarget import RetargetError, retarget_frame
from .template import TemplateDocument
from .types import (
    Diagnostic,
    JobResult,
    JointTransformSample,
    MappingSet,
    ProgressEvent,
    ProgressStage,
    ReferencePose,
    RetargetCache,
    SkeletonSnapshot,
)


class JobState(str, Enum):
    """Observable synchronous task states."""

    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class ProgressCallbackError(RuntimeError):
    """Raised when an observer cannot consume a progress event."""


@dataclass(frozen=True)
class JobConfig:
    """Pure task options shared by UI, preview and future batch callers."""

    cancel_check_interval: int = 1
    root_joint: str | None = None
    rotate_orders: Mapping[str, str] | None = None

    def __post_init__(self) -> None:
        if isinstance(self.cancel_check_interval, bool) or self.cancel_check_interval < 1:
            raise ValueError("cancel_check_interval must be a positive integer")
        if int(self.cancel_check_interval) != self.cancel_check_interval:
            raise ValueError("cancel_check_interval must be a positive integer")
        if self.root_joint is not None and (
            not isinstance(self.root_joint, str) or not self.root_joint.strip()
        ):
            raise ValueError("root_joint must be a non-empty string when provided")


def _error(code: str, message: str, details: Mapping[str, Any] | None = None) -> Diagnostic:
    return Diagnostic.blocking(code, message, details or {})


class RetargetJob:
    """Run one deterministic retarget calculation without Maya or Qt state."""

    def __init__(
        self,
        source_snapshot: SkeletonSnapshot,
        target_snapshot: SkeletonSnapshot,
        template: TemplateDocument | MappingSet,
        *,
        config: JobConfig | None = None,
    ) -> None:
        self.source_snapshot = source_snapshot
        self.target_snapshot = target_snapshot
        self.template = template
        self.config = config or JobConfig()
        self.state = JobState.IDLE
        self._validate_constructor_inputs()

    def _validate_constructor_inputs(self) -> None:
        if not isinstance(self.source_snapshot, SkeletonSnapshot):
            raise TypeError("source_snapshot must be a SkeletonSnapshot")
        if not isinstance(self.target_snapshot, SkeletonSnapshot):
            raise TypeError("target_snapshot must be a SkeletonSnapshot")
        if not isinstance(self.template, (TemplateDocument, MappingSet)):
            raise TypeError("template must be a TemplateDocument or MappingSet")
        if not isinstance(self.config, JobConfig):
            raise TypeError("config must be a JobConfig")

    @property
    def mapping(self) -> MappingSet:
        """Return the mapping consumed by the current job."""
        if isinstance(self.template, TemplateDocument):
            return self.template.mapping
        return self.template

    def _validate_run_inputs(
        self,
        source_reference: ReferencePose,
        target_reference: ReferencePose,
        source_frames: Mapping[int, Mapping[str, Sequence[float] | JointTransformSample]]
        | Iterable[tuple[int, Mapping[str, Sequence[float] | JointTransformSample]]],
    ) -> list[tuple[int, Mapping[str, Sequence[float] | JointTransformSample]]]:
        if not isinstance(source_reference, ReferencePose):
            raise TypeError("source_reference must be a ReferencePose")
        if not isinstance(target_reference, ReferencePose):
            raise TypeError("target_reference must be a ReferencePose")
        if not isinstance(source_frames, Mapping) and not isinstance(source_frames, Iterable):
            raise TypeError("source_frames must be a frame mapping or iterable")
        items = (
            list(source_frames.items())
            if isinstance(source_frames, Mapping)
            else list(source_frames)
        )
        normalized: list[tuple[int, Mapping[str, Sequence[float] | JointTransformSample]]]
        normalized = []
        seen_frames: set[int] = set()
        for frame, current in items:
            if isinstance(frame, bool) or int(frame) != frame:
                raise ValueError("source frame numbers must be integers")
            if not isinstance(current, Mapping):
                raise TypeError("each source frame must map joint names to transforms")
            frame_number = int(frame)
            if frame_number in seen_frames:
                raise ValueError("source frame numbers must be unique")
            seen_frames.add(frame_number)
            normalized.append((frame_number, current))
        normalized.sort(key=lambda item: item[0])
        if self.source_snapshot.up_axis != "Y" or self.target_snapshot.up_axis != "Y":
            raise ValueError("RetargetJob requires Y-up source and target snapshots")
        if self.source_snapshot.scene_unit != self.target_snapshot.scene_unit:
            raise ValueError("source and target snapshots must use the same scene unit")
        return normalized

    def run(
        self,
        source_reference: ReferencePose,
        target_reference: ReferencePose,
        source_frames: Mapping[int, Mapping[str, Sequence[float] | JointTransformSample]]
        | Iterable[tuple[int, Mapping[str, Sequence[float] | JointTransformSample]]],
        *,
        cancel_requested: Callable[[], bool] | None = None,
        progress_callback: Callable[[ProgressEvent], None] | None = None,
    ) -> JobResult:
        """Calculate a cache, or return a diagnostic-bearing cancelled result."""
        self.state = JobState.RUNNING
        try:
            frames = self._validate_run_inputs(source_reference, target_reference, source_frames)
            self._emit_progress(
                progress_callback,
                ProgressEvent(ProgressStage.CALCULATING, 0, len(frames), "Calculation started."),
            )
            cache_frames = []
            for index, (frame, current) in enumerate(frames):
                if index % self.config.cancel_check_interval == 0 and self._is_cancelled(
                    cancel_requested
                ):
                    self.state = JobState.CANCELLED
                    self._emit_progress(
                        progress_callback,
                        ProgressEvent(
                            ProgressStage.CALCULATING,
                            index,
                            len(frames),
                            "Calculation cancelled.",
                            cancelled=True,
                        ),
                    )
                    return JobResult(
                        cache=None,
                        diagnostics=(
                            Diagnostic.info(
                                "JOB_CANCELLED",
                                "Retarget calculation was cancelled.",
                            ),
                        ),
                        cancelled=True,
                    )
                cache_frames.append(
                    retarget_frame(
                        frame,
                        current,
                        source_reference,
                        target_reference,
                        self.mapping,
                        root_joint=self.config.root_joint,
                        rotate_orders=self.config.rotate_orders,
                    )
                )
                self._emit_progress(
                    progress_callback,
                    ProgressEvent(
                        ProgressStage.CALCULATING,
                        index + 1,
                        len(frames),
                        "Calculated frame {}.".format(frame),
                    ),
                )
            if self._is_cancelled(cancel_requested):
                self.state = JobState.CANCELLED
                self._emit_progress(
                    progress_callback,
                    ProgressEvent(
                        ProgressStage.CALCULATING,
                        len(frames),
                        len(frames),
                        "Calculation cancelled.",
                        cancelled=True,
                    ),
                )
                return JobResult(
                    cache=None,
                    diagnostics=(
                        Diagnostic.info(
                            "JOB_CANCELLED",
                            "Retarget calculation was cancelled.",
                        ),
                    ),
                    cancelled=True,
                )
            self.state = JobState.COMPLETED
            self._emit_progress(
                progress_callback,
                ProgressEvent(
                    ProgressStage.CALCULATING,
                    len(frames),
                    len(frames),
                    "Calculation complete.",
                    cancellable=False,
                ),
            )
            return JobResult(cache=RetargetCache(frames=tuple(cache_frames)))
        except ProgressCallbackError as exc:
            self.state = JobState.FAILED
            return JobResult(
                cache=None,
                diagnostics=(
                    _error("JOB_PROGRESS_CALLBACK_FAILED", str(exc)),
                ),
            )
        except RetargetError as exc:
            self.state = JobState.FAILED
            return JobResult(cache=None, diagnostics=(exc.diagnostic,))
        except (TypeError, ValueError) as exc:
            self.state = JobState.FAILED
            return JobResult(
                cache=None,
                diagnostics=(_error("JOB_INPUT_INVALID", str(exc)),),
            )

    @staticmethod
    def _is_cancelled(cancel_requested: Callable[[], bool] | None) -> bool:
        if cancel_requested is None:
            return False
        try:
            return bool(cancel_requested())
        except Exception as exc:
            raise ValueError("cancel callback failed: {}".format(exc)) from exc

    @staticmethod
    def _emit_progress(
        callback: Callable[[ProgressEvent], None] | None,
        event: ProgressEvent,
    ) -> None:
        if callback is None:
            return
        try:
            callback(event)
        except Exception as exc:
            raise ProgressCallbackError("progress callback failed: {}".format(exc)) from exc
