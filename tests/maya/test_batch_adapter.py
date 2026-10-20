"""Maya integration checks for folder discovery and pending-task cancellation."""

from __future__ import annotations

import maya.cmds as cmds

from retarget_pro.maya_adapter import batch


def test_discover_inputs_and_cancel_pending_tasks(tmp_path) -> None:
    input_directory = tmp_path / "inputs"
    output_directory = tmp_path / "outputs"
    input_directory.mkdir()
    output_directory.mkdir()
    (input_directory / "run.fbx").write_bytes(b"placeholder")
    (input_directory / "walk.bvh").write_text("HIERARCHY\n", encoding="utf-8")
    (input_directory / "ignore.txt").write_text("ignore", encoding="utf-8")
    target = cmds.joint(name="batch_target_root")

    inputs = batch.discover_inputs(input_directory)
    assert [path.name for path in inputs] == ["run.fbx", "walk.bvh"]
    result = batch.run_folder_batch(
        input_directory,
        output_directory,
        target,
        cancel_requested=lambda: True,
    )
    assert [item.status for item in result.items] == ["cancelled", "cancelled"]
    assert result.to_dict()["counts"] == {"succeeded": 0, "failed": 0, "cancelled": 2}
    assert cmds.objExists(target)


def test_batch_error_preserves_stable_diagnostic() -> None:
    error = batch._error("BATCH_TEST_ERROR", "Test batch error.", {"reason": "details"})

    diagnostic = batch._diagnostic_from_exception(error, "task_0001")

    assert diagnostic.code == "BATCH_TEST_ERROR"
    assert diagnostic.message == "Test batch error."
    assert diagnostic.details["reason"] == "details"


def test_batch_report_writes_cancelled_items(tmp_path) -> None:
    input_directory = tmp_path / "inputs"
    output_directory = tmp_path / "outputs"
    input_directory.mkdir()
    output_directory.mkdir()
    (input_directory / "walk.bvh").write_text("HIERARCHY\n", encoding="utf-8")
    target = cmds.joint(name="batch_report_target_root")
    result = batch.run_folder_batch(
        input_directory,
        output_directory,
        target,
        cancel_requested=lambda: True,
    )

    report = batch.build_batch_report(result)
    path = report.write_json(output_directory / "retarget_batch_report.json")
    payload = __import__("json").loads(path.read_text(encoding="utf-8"))
    assert payload["counts"] == {"succeeded": 0, "failed": 0, "cancelled": 1}
    assert payload["tasks"][0]["status"] == "cancelled"
