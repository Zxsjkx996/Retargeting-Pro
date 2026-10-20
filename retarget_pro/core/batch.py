"""Pure-data sequential batch execution for V1 retarget jobs."""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Iterable, Mapping, Sequence

from .job import RetargetJob
from .types import Diagnostic, JointTransformSample, JobResult, ProgressEvent, ReferencePose


SourceFrame = Mapping[str, Sequence[float] | JointTransformSample]
SourceFrames = Mapping[int, SourceFrame] | Iterable[tuple[int, SourceFrame]]


class BatchTaskStatus(str, Enum):
    """Terminal state of one batch item."""

    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class BatchTask:
    """One isolated input/output identity and the pure data for a RetargetJob."""

    task_id: str
    input_id: str
    output_id: str | None
    job: RetargetJob
    source_reference: ReferencePose
    target_reference: ReferencePose
    source_frames: SourceFrames

    def __post_init__(self) -> None:
        for field_name in ("task_id", "input_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError("{} must be a non-empty string".format(field_name))
        if self.output_id is not None and (
            not isinstance(self.output_id, str) or not self.output_id.strip()
        ):
            raise ValueError("output_id must be a non-empty string when provided")
        if not isinstance(self.job, RetargetJob):
            raise TypeError("job must be a RetargetJob")
        if not isinstance(self.source_reference, ReferencePose):
            raise TypeError("source_reference must be a ReferencePose")
        if not isinstance(self.target_reference, ReferencePose):
            raise TypeError("target_reference must be a ReferencePose")


@dataclass(frozen=True)
class BatchTaskResult:
    """Independent result for one batch task."""

    task_id: str
    input_id: str
    output_id: str | None
    status: BatchTaskStatus
    elapsed_seconds: float
    job_result: JobResult | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    acceptance_report: Any | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, BatchTaskStatus):
            raise TypeError("status must be a BatchTaskStatus")
        if self.elapsed_seconds < 0.0:
            raise ValueError("elapsed_seconds must be non-negative")
        if self.job_result is not None and not isinstance(self.job_result, JobResult):
            raise TypeError("job_result must be a JobResult or None")
        if any(not isinstance(item, Diagnostic) for item in self.diagnostics):
            raise TypeError("diagnostics must contain Diagnostic values")
        if self.acceptance_report is not None and not callable(
            getattr(self.acceptance_report, "to_dict", None)
        ):
            raise TypeError("acceptance_report must provide to_dict()")

    @property
    def cache(self):
        """Return the successful cache, if this task produced one."""
        return self.job_result.cache if self.job_result is not None else None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible task result."""
        return {
            "task_id": self.task_id,
            "input_id": self.input_id,
            "output_id": self.output_id,
            "status": self.status.value,
            "elapsed_seconds": self.elapsed_seconds,
            "job_result": self.job_result.to_dict() if self.job_result is not None else None,
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "acceptance_report": (
                self.acceptance_report.to_dict() if self.acceptance_report is not None else None
            ),
        }

    @property
    def quantitative_report(self) -> Any | None:
        """Return the optional quantitative acceptance report for this task."""
        return self.acceptance_report


@dataclass(frozen=True)
class BatchResult:
    """Aggregate result preserving input order and independent task outcomes."""

    tasks: tuple[BatchTaskResult, ...]

    @property
    def succeeded(self) -> tuple[BatchTaskResult, ...]:
        """Return successful task results."""
        return tuple(item for item in self.tasks if item.status is BatchTaskStatus.SUCCEEDED)

    @property
    def failed(self) -> tuple[BatchTaskResult, ...]:
        """Return failed task results."""
        return tuple(item for item in self.tasks if item.status is BatchTaskStatus.FAILED)

    @property
    def cancelled(self) -> tuple[BatchTaskResult, ...]:
        """Return cancelled task results."""
        return tuple(item for item in self.tasks if item.status is BatchTaskStatus.CANCELLED)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible batch summary."""
        return {
            "tasks": [item.to_dict() for item in self.tasks],
            "counts": {
                "succeeded": len(self.succeeded),
                "failed": len(self.failed),
                "cancelled": len(self.cancelled),
            },
        }


def _cancelled_result(task: BatchTask, elapsed_seconds: float, reason: str) -> BatchTaskResult:
    diagnostic = Diagnostic.info("BATCH_TASK_CANCELLED", reason, {"task_id": task.task_id})
    return BatchTaskResult(
        task_id=task.task_id,
        input_id=task.input_id,
        output_id=task.output_id,
        status=BatchTaskStatus.CANCELLED,
        elapsed_seconds=elapsed_seconds,
        diagnostics=(diagnostic,),
    )


def _run_task(
    task: BatchTask,
    cancel_requested: Callable[[], bool] | None,
    progress_callback: Callable[[str, ProgressEvent], None] | None,
) -> BatchTaskResult:
    started = time.perf_counter()
    try:
        result = task.job.run(
            task.source_reference,
            task.target_reference,
            task.source_frames,
            cancel_requested=cancel_requested,
            progress_callback=(
                (lambda event: progress_callback(task.task_id, event))
                if progress_callback is not None
                else None
            ),
        )
    except Exception as exc:
        diagnostic = Diagnostic.blocking(
            "BATCH_TASK_EXCEPTION",
            "Batch task raised an unexpected exception.",
            {"task_id": task.task_id, "reason": str(exc)},
        )
        return BatchTaskResult(
            task_id=task.task_id,
            input_id=task.input_id,
            output_id=task.output_id,
            status=BatchTaskStatus.FAILED,
            elapsed_seconds=time.perf_counter() - started,
            diagnostics=(diagnostic,),
        )

    elapsed = time.perf_counter() - started
    if result.cancelled:
        return BatchTaskResult(
            task_id=task.task_id,
            input_id=task.input_id,
            output_id=task.output_id,
            status=BatchTaskStatus.CANCELLED,
            elapsed_seconds=elapsed,
            job_result=result,
            diagnostics=result.diagnostics,
        )
    if result.cache is None or any(item.level.value == "blocking" for item in result.diagnostics):
        return BatchTaskResult(
            task_id=task.task_id,
            input_id=task.input_id,
            output_id=task.output_id,
            status=BatchTaskStatus.FAILED,
            elapsed_seconds=elapsed,
            job_result=result,
            diagnostics=result.diagnostics,
        )
    return BatchTaskResult(
        task_id=task.task_id,
        input_id=task.input_id,
        output_id=task.output_id,
        status=BatchTaskStatus.SUCCEEDED,
        elapsed_seconds=elapsed,
        job_result=result,
        diagnostics=result.diagnostics,
    )


def run_batch(
    tasks: Sequence[BatchTask],
    *,
    cancel_requested: Callable[[], bool] | None = None,
    progress_callback: Callable[[str, ProgressEvent], None] | None = None,
) -> BatchResult:
    """Run jobs sequentially, retaining independent results after failures."""
    task_list = tuple(tasks)
    if any(not isinstance(task, BatchTask) for task in task_list):
        raise TypeError("tasks must contain BatchTask values")
    task_ids = [task.task_id for task in task_list]
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("task_id values must be unique")

    results: list[BatchTaskResult] = []
    stop_pending = False
    for task in task_list:
        if stop_pending:
            results.append(_cancelled_result(task, 0.0, "Batch cancellation skipped this task."))
            continue
        try:
            if cancel_requested is not None and cancel_requested():
                stop_pending = True
                results.append(_cancelled_result(task, 0.0, "Batch cancellation requested."))
                continue
        except Exception as exc:
            stop_pending = True
            diagnostic = Diagnostic.blocking(
                "BATCH_CANCEL_CALLBACK_FAILED",
                "Batch cancellation callback failed.",
                {"reason": str(exc), "task_id": task.task_id},
            )
            results.append(
                BatchTaskResult(
                    task_id=task.task_id,
                    input_id=task.input_id,
                    output_id=task.output_id,
                    status=BatchTaskStatus.FAILED,
                    elapsed_seconds=0.0,
                    diagnostics=(diagnostic,),
                )
            )
            continue
        result = _run_task(task, cancel_requested, progress_callback)
        results.append(result)
        if result.status is BatchTaskStatus.CANCELLED:
            stop_pending = True
    return BatchResult(tasks=tuple(results))
