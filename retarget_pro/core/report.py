"""Pure quantitative reports for cached grounding results."""

from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .batch import BatchResult, BatchTaskResult
from .grounding import GroundingConfig, GroundingResult
from .types import Diagnostic, DiagnosticLevel


REPORT_SCHEMA_VERSION = 1
DEFAULT_FOOT_ERROR_THRESHOLD = 0.01
BATCH_REPORT_SCHEMA_VERSION = 1


def _finite_number(value: float, field_name: str) -> float:
    """Validate and normalize a finite report number."""
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a finite number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{field_name} must be a finite number")
    return number


@dataclass(frozen=True)
class GroundingAcceptanceReport:
    """Stable, JSON-compatible quantitative grounding acceptance report."""

    frame_count: int
    frame_start: int | None
    frame_end: int | None
    contact_frames: tuple[int, ...]
    penetration_frames: tuple[int, ...]
    max_foot_error: float
    rms_foot_error: float
    foot_error_threshold: float
    elapsed_seconds: float
    passed: bool
    frames: tuple[dict[str, Any], ...]
    diagnostics: tuple[Diagnostic, ...] = ()
    ground_y: float | None = None
    grounding_parameters: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.frame_count, bool) or self.frame_count < 0:
            raise ValueError("frame_count must be a non-negative integer")
        if self.frame_start is not None and self.frame_end is not None:
            if self.frame_start > self.frame_end:
                raise ValueError("frame_start must not exceed frame_end")
        if any(not isinstance(frame, int) or isinstance(frame, bool) for frame in self.contact_frames):
            raise ValueError("contact_frames must contain integers")
        if any(
            not isinstance(frame, int) or isinstance(frame, bool)
            for frame in self.penetration_frames
        ):
            raise ValueError("penetration_frames must contain integers")
        for field_name in (
            "max_foot_error",
            "rms_foot_error",
            "foot_error_threshold",
            "elapsed_seconds",
        ):
            value = _finite_number(getattr(self, field_name), field_name)
            if field_name in {"rms_foot_error", "max_foot_error", "foot_error_threshold"}:
                if value < 0.0:
                    raise ValueError(f"{field_name} must be non-negative")
            elif value < 0.0:
                raise ValueError("elapsed_seconds must be non-negative")
            object.__setattr__(self, field_name, value)
        if self.ground_y is not None:
            object.__setattr__(self, "ground_y", _finite_number(self.ground_y, "ground_y"))
        if not isinstance(self.passed, bool):
            raise TypeError("passed must be a bool")
        if len(self.frames) != self.frame_count:
            raise ValueError("frames length must equal frame_count")
        if any(not isinstance(item, Diagnostic) for item in self.diagnostics):
            raise TypeError("diagnostics must contain Diagnostic values")
        if not isinstance(self.grounding_parameters, Mapping):
            raise TypeError("grounding_parameters must be a mapping")
        try:
            json.dumps(dict(self.grounding_parameters), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise TypeError("grounding_parameters must be JSON serializable") from exc

    @property
    def warnings(self) -> tuple[Diagnostic, ...]:
        """Return non-blocking diagnostics suitable for a report warning list."""
        return tuple(
            item for item in self.diagnostics if item.level is not DiagnosticLevel.BLOCKING
        )

    def to_dict(self) -> dict[str, Any]:
        """Return the stable public report representation."""
        return {
            "schema_version": REPORT_SCHEMA_VERSION,
            "kind": "grounding_acceptance",
            "frame_count": self.frame_count,
            "frame_start": self.frame_start,
            "frame_end": self.frame_end,
            "ground_y": self.ground_y,
            "grounding_parameters": dict(self.grounding_parameters),
            "contact_frames": list(self.contact_frames),
            "penetration_frames": list(self.penetration_frames),
            "penetration_frame_count": len(self.penetration_frames),
            "max_foot_error": self.max_foot_error,
            "rms_foot_error": self.rms_foot_error,
            "foot_error_threshold": self.foot_error_threshold,
            "elapsed_seconds": self.elapsed_seconds,
            "passed": self.passed,
            "frames": [dict(item) for item in self.frames],
            "diagnostics": [item.to_dict() for item in self.diagnostics],
            "warnings": [item.to_dict() for item in self.warnings],
        }

    def to_json(self) -> str:
        """Serialize the report deterministically as UTF-8-compatible JSON text."""
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        ) + "\n"

    def write_json(self, path: str | os.PathLike[str]) -> Path:
        """Atomically write the report to ``path`` and return its resolved path."""
        destination = Path(path)
        if not destination.name:
            raise ValueError("report path must include a file name")
        parent = destination.parent
        if not parent.exists() or not parent.is_dir():
            raise ValueError("report parent directory does not exist")
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=parent,
                prefix=f".{destination.name}.",
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary_path = Path(stream.name)
                stream.write(self.to_json())
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, destination)
        except OSError as exc:
            raise OSError(f"could not write grounding report: {destination}") from exc
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()
        return destination


def build_grounding_report(
    result: GroundingResult,
    *,
    elapsed_seconds: float = 0.0,
    foot_error_threshold: float = DEFAULT_FOOT_ERROR_THRESHOLD,
    config: GroundingConfig | None = None,
) -> GroundingAcceptanceReport:
    """Build a report from V1 grounding output without changing its cache."""
    if not isinstance(result, GroundingResult):
        raise TypeError("result must be a GroundingResult")
    threshold = _finite_number(foot_error_threshold, "foot_error_threshold")
    if threshold < 0.0:
        raise ValueError("foot_error_threshold must be non-negative")
    elapsed = _finite_number(elapsed_seconds, "elapsed_seconds")
    if elapsed < 0.0:
        raise ValueError("elapsed_seconds must be non-negative")
    settings = config or GroundingConfig()
    if not isinstance(settings, GroundingConfig):
        raise TypeError("config must be a GroundingConfig")

    report_frames: list[dict[str, Any]] = []
    contact_frames: list[int] = []
    penetration_frames: list[int] = []
    squared_errors: list[float] = []
    max_error = 0.0
    for frame in result.frames:
        residuals = {name: float(value) for name, value in sorted(frame.residuals.items())}
        errors = {name: abs(value) for name, value in residuals.items()}
        frame_max = max(errors.values(), default=0.0)
        frame_rms = math.sqrt(
            sum(value * value for value in residuals.values()) / len(residuals)
        ) if residuals else 0.0
        squared_errors.extend(value * value for value in residuals.values())
        max_error = max(max_error, frame_max)
        if frame.stable_feet:
            contact_frames.append(frame.frame)
        if frame.penetration:
            penetration_frames.append(frame.frame)
        report_frames.append(
            {
                "frame": frame.frame,
                "contact_feet": list(frame.stable_feet),
                "support_foot": frame.support_foot,
                "residuals": residuals,
                "errors": errors,
                "max_foot_error": frame_max,
                "rms_foot_error": frame_rms,
                "penetration": frame.penetration,
            }
        )
    rms_error = math.sqrt(sum(squared_errors) / len(squared_errors)) if squared_errors else 0.0
    passed = max_error < threshold and not penetration_frames
    frame_numbers = [item.frame for item in result.frames]
    return GroundingAcceptanceReport(
        frame_count=len(report_frames),
        frame_start=min(frame_numbers) if frame_numbers else None,
        frame_end=max(frame_numbers) if frame_numbers else None,
        ground_y=result.ground_y,
        contact_frames=tuple(contact_frames),
        penetration_frames=tuple(penetration_frames),
        max_foot_error=max_error,
        rms_foot_error=rms_error,
        foot_error_threshold=threshold,
        elapsed_seconds=elapsed,
        passed=passed,
        frames=tuple(report_frames),
        diagnostics=result.diagnostics,
        grounding_parameters={
            "speed_threshold": settings.speed_threshold,
            "min_contact_frames": settings.min_contact_frames,
            "double_foot_error_threshold": settings.double_foot_error_threshold,
            "smoothing_window": settings.smoothing_window,
            "contact_height_threshold": settings.contact_height_threshold,
        },
    )


@dataclass(frozen=True)
class BatchReport:
    """Stable machine-readable report for one sequential batch run."""

    tasks: tuple[dict[str, Any], ...]
    elapsed_seconds: float

    def __post_init__(self) -> None:
        elapsed = _finite_number(self.elapsed_seconds, "elapsed_seconds")
        if elapsed < 0.0:
            raise ValueError("elapsed_seconds must be non-negative")
        object.__setattr__(self, "elapsed_seconds", elapsed)
        try:
            json.dumps(list(self.tasks), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise TypeError("tasks must be JSON serializable") from exc

    @property
    def counts(self) -> dict[str, int]:
        """Return task counts grouped by stable status value."""
        counts = {"succeeded": 0, "failed": 0, "cancelled": 0}
        for task in self.tasks:
            status = str(task.get("status", ""))
            if status in counts:
                counts[status] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        """Return the stable batch report representation."""
        return {
            "schema_version": BATCH_REPORT_SCHEMA_VERSION,
            "kind": "batch",
            "elapsed_seconds": self.elapsed_seconds,
            "counts": self.counts,
            "tasks": [dict(task) for task in self.tasks],
        }

    def to_json(self) -> str:
        """Serialize the batch report deterministically."""
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        ) + "\n"

    def write_json(self, path: str | os.PathLike[str]) -> Path:
        """Atomically write the batch report and return its destination path."""
        destination = Path(path)
        if not destination.name:
            raise ValueError("report path must include a file name")
        parent = destination.parent
        if not parent.exists() or not parent.is_dir():
            raise ValueError("report parent directory does not exist")
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=parent,
                prefix=".{}.".format(destination.name),
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary_path = Path(stream.name)
                stream.write(self.to_json())
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_path, destination)
        except OSError as exc:
            raise OSError("could not write batch report: {}".format(destination)) from exc
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()
        return destination


def _batch_task_report(task: BatchTaskResult) -> dict[str, Any]:
    warnings = [
        item.to_dict()
        for item in task.diagnostics
        if item.level is not DiagnosticLevel.BLOCKING
    ]
    return {
        "task_id": task.task_id,
        "input_path": task.input_id,
        "output_path": task.output_id,
        "status": task.status.value,
        "elapsed_seconds": task.elapsed_seconds,
        "warnings": warnings,
        "diagnostics": [item.to_dict() for item in task.diagnostics],
        "quantitative_acceptance": (
            task.acceptance_report.to_dict() if task.acceptance_report is not None else None
        ),
    }


def build_batch_report(
    result: BatchResult,
    *,
    elapsed_seconds: float | None = None,
) -> BatchReport:
    """Build a JSON report from independent batch task results."""
    if not isinstance(result, BatchResult):
        raise TypeError("result must be a BatchResult")
    elapsed = (
        sum(float(task.elapsed_seconds) for task in result.tasks)
        if elapsed_seconds is None
        else _finite_number(elapsed_seconds, "elapsed_seconds")
    )
    if elapsed < 0.0:
        raise ValueError("elapsed_seconds must be non-negative")
    return BatchReport(
        tasks=tuple(_batch_task_report(task) for task in result.tasks),
        elapsed_seconds=elapsed,
    )
