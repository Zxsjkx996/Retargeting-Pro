"""Maya-side sequential batch retargeting for the batch folder UI."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

import maya.cmds as cmds

from retarget_pro.core.types import Diagnostic
from retarget_pro.core.report import BatchReport
from retarget_pro.maya_adapter import bvh_importer, file_io, workflow


BatchCallback = Callable[[str, str], None]
CancelCallback = Callable[[], bool]


class BatchError(RuntimeError):
    """Raised when a batch-level input or configuration error has a diagnostic."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class BatchItemResult:
    """Result for one Maya batch item."""

    task_id: str
    input_path: str
    output_path: str | None
    status: str
    elapsed_seconds: float
    diagnostics: tuple[Diagnostic, ...] = ()

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible item result."""
        return {
            "task_id": self.task_id,
            "input_path": self.input_path,
            "output_path": self.output_path,
            "status": self.status,
            "elapsed_seconds": self.elapsed_seconds,
            "diagnostics": [item.to_dict() for item in self.diagnostics],
        }


@dataclass(frozen=True)
class BatchRunResult:
    """Ordered aggregate result for a Maya batch run."""

    items: tuple[BatchItemResult, ...]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible aggregate result."""
        counts = {"succeeded": 0, "failed": 0, "cancelled": 0}
        for item in self.items:
            if item.status in counts:
                counts[item.status] += 1
        return {"items": [item.to_dict() for item in self.items], "counts": counts}


def build_batch_report(
    result: BatchRunResult,
    *,
    elapsed_seconds: float | None = None,
) -> BatchReport:
    """Convert Maya batch outcomes to the shared machine-readable report contract."""
    if not isinstance(result, BatchRunResult):
        raise TypeError("result must be a BatchRunResult")
    tasks = []
    for item in result.items:
        warning_items = [
            diagnostic.to_dict()
            for diagnostic in item.diagnostics
            if diagnostic.level.value != "blocking"
        ]
        tasks.append(
            {
                "task_id": item.task_id,
                "input_id": item.input_path,
                "output_id": item.output_path,
                "status": item.status,
                "elapsed_seconds": item.elapsed_seconds,
                "warnings": warning_items,
                "diagnostics": [diagnostic.to_dict() for diagnostic in item.diagnostics],
                "quantitative_acceptance": None,
            }
        )
    elapsed = (
        sum(item.elapsed_seconds for item in result.items)
        if elapsed_seconds is None
        else float(elapsed_seconds)
    )
    return BatchReport(tasks=tuple(tasks), elapsed_seconds=elapsed)


def _error(code: str, message: str, details: dict[str, object] | None = None) -> BatchError:
    """Create a blocking adapter error with a stable diagnostic."""
    return BatchError(Diagnostic.blocking(code, message, details or {}))


def discover_inputs(input_directory: str | Path) -> tuple[Path, ...]:
    """Return sorted FBX/BVH inputs from one existing folder."""
    directory = Path(input_directory).expanduser()
    if not directory.is_dir():
        raise _error(
            "BATCH_INPUT_DIRECTORY_INVALID",
            "Batch input directory does not exist.",
            {"directory": str(directory)},
        )
    return tuple(
        sorted(
            (
                path.resolve()
                for path in directory.iterdir()
                if path.suffix.lower() in {".fbx", ".bvh"}
            ),
            key=lambda path: path.name.lower(),
        )
    )


def scene_target_roots() -> tuple[str, ...]:
    """Return top-level Maya joint roots available as batch targets."""
    roots = []
    for joint in cmds.ls(type="joint", long=True) or []:
        parent_joints = cmds.listRelatives(joint, parent=True, type="joint", fullPath=True) or []
        if not parent_joints:
            roots.append(str(joint))
    return tuple(sorted(roots))


def _allocate_namespace(stem: str) -> str:
    """Allocate a fresh Maya namespace for a BVH import."""
    base = file_io._NAMESPACE_INVALID_CHARS.sub("_", stem).strip("_") or "imported"
    if not base[0].isalpha() and base[0] != "_":
        base = "_" + base
    original = cmds.namespaceInfo(currentNamespace=True)
    try:
        cmds.namespace(setNamespace=":")
        candidate = base
        suffix = 1
        while cmds.namespace(exists=candidate):
            candidate = "{}{}".format(base, suffix)
            suffix += 1
        return candidate
    finally:
        cmds.namespace(setNamespace=original)


def _import_input(path: Path) -> tuple[str, tuple[str, ...]]:
    """Import one supported file and return its root and created nodes."""
    if path.suffix.lower() == ".fbx":
        result = file_io.import_fbx(path)
        if len(result.root_joints) != 1:
            raise _error(
                "BATCH_SOURCE_ROOT_AMBIGUOUS",
                "Batch input must contain exactly one root joint.",
                {"path": str(path), "roots": list(result.root_joints)},
            )
        return result.root_joints[0], result.imported_nodes

    namespace = _allocate_namespace(path.stem)
    result = bvh_importer.import_bvh(path, namespace=namespace)
    nodes = tuple(cmds.ls("{}:*".format(namespace), long=True) or ())
    return result.root_joint, nodes


def _hierarchy(root: str) -> tuple[str, ...]:
    """Return a joint hierarchy including the root."""
    descendants = cmds.listRelatives(root, allDescendents=True, type="joint", fullPath=True) or []
    return (root, *tuple(reversed(descendants)))


def _animation_range(root: str) -> tuple[int, int]:
    """Read the integer key range from all joints, falling back to frame one."""
    times: list[float] = []
    for joint in _hierarchy(root):
        times.extend(
            float(value) for value in (cmds.keyframe(joint, query=True, timeChange=True) or [])
        )
    if not times:
        return 1, 1
    return int(round(min(times))), int(round(max(times)))


def _duplicate_target(root: str) -> str:
    """Duplicate the target hierarchy without copying input connections."""
    duplicate = cmds.duplicate(
        root, renameChildren=True, inputConnections=False, returnRootsOnly=True
    )
    if not duplicate:
        raise _error("BATCH_TARGET_DUPLICATE_FAILED", "Target skeleton could not be duplicated.")
    copied_root = str(duplicate[0])
    cmds.cutKey(_hierarchy(copied_root), clear=True)
    return copied_root


def _output_path(input_path: Path, output_directory: Path) -> Path:
    """Allocate a non-existing FBX output path for either supported input type."""
    if not output_directory.is_dir():
        raise _error(
            "BATCH_OUTPUT_DIRECTORY_INVALID",
            "Batch output directory does not exist.",
            {"directory": str(output_directory)},
        )
    base = output_directory / (input_path.stem + "_retargeted.fbx")
    candidate = base
    suffix = 1
    while candidate.exists():
        candidate = output_directory / "{}_retargeted{}.fbx".format(input_path.stem, suffix)
        suffix += 1
    return candidate


def _diagnostic_from_exception(exc: Exception, task_id: str) -> Diagnostic:
    """Normalize adapter/core exceptions into one batch diagnostic."""
    diagnostic = getattr(exc, "diagnostic", None)
    if diagnostic is None and exc.args and isinstance(exc.args[0], Diagnostic):
        diagnostic = exc.args[0]
    if isinstance(diagnostic, Diagnostic):
        return diagnostic
    return Diagnostic.blocking(
        "BATCH_ITEM_FAILED",
        "Batch item failed.",
        {"task_id": task_id, "reason": str(exc)},
    )


def run_folder_batch(
    input_directory: str | Path,
    output_directory: str | Path,
    target_root: str,
    *,
    cancel_requested: CancelCallback | None = None,
    progress_callback: BatchCallback | None = None,
) -> BatchRunResult:
    """Retarget each FBX/BVH input against a duplicated target skeleton."""
    inputs = discover_inputs(input_directory)
    if not inputs:
        raise _error("BATCH_INPUTS_EMPTY", "Input directory contains no FBX or BVH files.")
    targets = cmds.ls(target_root, type="joint", long=True) or []
    if len(targets) != 1:
        raise _error(
            "BATCH_TARGET_ROOT_INVALID",
            "Batch target root must resolve to exactly one joint.",
            {"target_root": target_root, "matches": list(targets)},
        )
    target_root = str(targets[0])
    output_directory = Path(output_directory).expanduser()
    results: list[BatchItemResult] = []
    cancelled = False
    for index, input_path in enumerate(inputs):
        task_id = "task_{:04d}".format(index + 1)
        if cancelled or (cancel_requested is not None and cancel_requested()):
            cancelled = True
            diagnostic = Diagnostic.info(
                "BATCH_TASK_CANCELLED",
                "Batch task was not started because cancellation was requested.",
                {"task_id": task_id},
            )
            results.append(
                BatchItemResult(task_id, str(input_path), None, "cancelled", 0.0, (diagnostic,))
            )
            if progress_callback is not None:
                progress_callback(task_id, "cancelled")
            continue

        started = time.perf_counter()
        imported_nodes: tuple[str, ...] = ()
        copied_target: str | None = None
        output_path: Path | None = None
        try:
            if progress_callback is not None:
                progress_callback(task_id, "running")
            source_root, imported_nodes = _import_input(input_path)
            copied_target = _duplicate_target(target_root)
            start_frame, end_frame = _animation_range(source_root)
            result = workflow.calculate_workflow(
                source_root,
                copied_target,
                start_frame,
                end_frame,
                source_reference_frame=start_frame,
                target_reference_frame=start_frame,
                preserve_horizontal=True,
            )
            workflow.bake_workflow(result, replace_existing=True)
            output_path = _output_path(input_path, output_directory)
            workflow.export_workflow(result, output_path)
            item = BatchItemResult(
                task_id,
                str(input_path),
                str(output_path),
                "succeeded",
                time.perf_counter() - started,
            )
        except Exception as exc:
            item = BatchItemResult(
                task_id,
                str(input_path),
                str(output_path) if output_path else None,
                "failed",
                time.perf_counter() - started,
                (_diagnostic_from_exception(exc, task_id),),
            )
        finally:
            cleanup_nodes = list(imported_nodes)
            if copied_target and cmds.objExists(copied_target):
                cleanup_nodes.append(copied_target)
            existing = [node for node in cleanup_nodes if cmds.objExists(node)]
            if existing:
                cmds.delete(existing)
        results.append(item)
        if progress_callback is not None:
            progress_callback(task_id, item.status)
    return BatchRunResult(tuple(results))
