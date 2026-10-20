import json

import pytest

from retarget_pro.core import batch, report
from retarget_pro.core.types import Diagnostic


def _acceptance_report() -> report.GroundingAcceptanceReport:
    return report.GroundingAcceptanceReport(
        frame_count=1,
        frame_start=1,
        frame_end=1,
        contact_frames=(1,),
        penetration_frames=(),
        max_foot_error=0.002,
        rms_foot_error=0.002,
        foot_error_threshold=0.01,
        elapsed_seconds=0.1,
        passed=True,
        frames=({"frame": 1, "max_foot_error": 0.002},),
    )


def test_batch_report_contains_independent_tasks_warnings_and_quantitative_acceptance() -> None:
    warning = Diagnostic.warning(
        "BATCH_INPUT_WARNING",
        "Input has a non-standard frame rate.",
        {"fps": 25},
    )
    failure = Diagnostic.blocking(
        "BATCH_IMPORT_FAILED",
        "Input could not be imported.",
        {"path": "bad.fbx"},
    )
    result = batch.BatchResult(
        tasks=(
            batch.BatchTaskResult(
                task_id="walk",
                input_id="walk.fbx",
                output_id="walk_retargeted.fbx",
                status=batch.BatchTaskStatus.SUCCEEDED,
                elapsed_seconds=1.25,
                diagnostics=(warning,),
                acceptance_report=_acceptance_report(),
            ),
            batch.BatchTaskResult(
                task_id="bad",
                input_id="bad.fbx",
                output_id=None,
                status=batch.BatchTaskStatus.FAILED,
                elapsed_seconds=0.5,
                diagnostics=(failure,),
            ),
        )
    )

    built = report.build_batch_report(result)

    assert built.counts == {"succeeded": 1, "failed": 1, "cancelled": 0}
    assert built.elapsed_seconds == pytest.approx(1.75)
    assert built.tasks[0]["input_path"] == "walk.fbx"
    assert built.tasks[0]["output_path"] == "walk_retargeted.fbx"
    assert built.tasks[0]["warnings"][0]["code"] == "BATCH_INPUT_WARNING"
    assert built.tasks[0]["quantitative_acceptance"]["kind"] == "grounding_acceptance"
    assert built.tasks[1]["warnings"] == []
    assert built.tasks[1]["diagnostics"][0]["code"] == "BATCH_IMPORT_FAILED"
    assert json.loads(built.to_json()) == built.to_dict()


def test_batch_report_writes_atomically_and_rejects_invalid_inputs(tmp_path) -> None:
    empty = report.build_batch_report(batch.BatchResult(tasks=()))
    destination = empty.write_json(tmp_path / "batch.json")
    assert destination.read_text(encoding="utf-8") == empty.to_json()

    with pytest.raises(ValueError, match="parent directory"):
        empty.write_json(tmp_path / "missing" / "batch.json")
    with pytest.raises(ValueError, match="elapsed_seconds"):
        report.build_batch_report(batch.BatchResult(tasks=()), elapsed_seconds=-1.0)

