import json

import pytest

from retarget_pro import core
from retarget_pro.core import batch, job, math3d
from retarget_pro.core.types import (
    JointSpec,
    MappingEntry,
    MappingSet,
    ReferencePose,
    SkeletonSnapshot,
)


def _task(task_id: str, *, invalid: bool = False) -> batch.BatchTask:
    source_name = "source:hips"
    target_name = "target:hips"
    source_snapshot = SkeletonSnapshot(source_name, (JointSpec(source_name, None),))
    target_snapshot = SkeletonSnapshot(target_name, (JointSpec(target_name, None),))
    mapping = MappingSet((MappingEntry(source_name, target_name, 1.0),))
    identity = math3d.identity_matrix()
    source_frames = {
        1: {source_name: identity},
        2: {} if invalid else {source_name: math3d.translation_matrix((2.0, 0.0, 0.0))},
    }
    return batch.BatchTask(
        task_id=task_id,
        input_id="{}.fbx".format(task_id),
        output_id="{}_out.fbx".format(task_id),
        job=job.RetargetJob(
            source_snapshot,
            target_snapshot,
            mapping,
            config=job.JobConfig(root_joint=source_name),
        ),
        source_reference=ReferencePose(1, {source_name: identity}),
        target_reference=ReferencePose(1, {target_name: identity}),
        source_frames=source_frames,
    )


def test_batch_continues_after_failure_and_preserves_each_identity() -> None:
    events = []
    result = batch.run_batch(
        (_task("ok-1"), _task("bad", invalid=True), _task("ok-2")),
        progress_callback=lambda task_id, event: events.append((task_id, event.completed)),
    )

    assert [item.status for item in result.tasks] == [
        batch.BatchTaskStatus.SUCCEEDED,
        batch.BatchTaskStatus.FAILED,
        batch.BatchTaskStatus.SUCCEEDED,
    ]
    assert [item.input_id for item in result.tasks] == ["ok-1.fbx", "bad.fbx", "ok-2.fbx"]
    assert result.tasks[1].diagnostics[0].code == "MISSING_SOURCE_CURRENT_MATRIX"
    assert len(result.succeeded) == 2
    assert len(result.failed) == 1
    assert {task_id for task_id, _ in events} == {"ok-1", "bad", "ok-2"}
    json.dumps(result.to_dict(), allow_nan=False)


def test_batch_cancellation_marks_current_and_pending_tasks_without_running_them() -> None:
    checks = 0

    def cancel_after_first_task() -> bool:
        nonlocal checks
        checks += 1
        return checks >= 5

    result = batch.run_batch(
        (_task("first"), _task("second"), _task("third")),
        cancel_requested=cancel_after_first_task,
    )

    assert result.tasks[0].status is batch.BatchTaskStatus.SUCCEEDED
    assert result.tasks[1].status is batch.BatchTaskStatus.CANCELLED
    assert result.tasks[2].status is batch.BatchTaskStatus.CANCELLED
    assert result.tasks[1].diagnostics[0].code == "BATCH_TASK_CANCELLED"
    assert result.tasks[2].elapsed_seconds == 0.0


def test_batch_rejects_duplicate_task_ids_and_invalid_task_values() -> None:
    with pytest.raises(ValueError, match="task_id"):
        batch.run_batch((_task("same"), _task("same")))
    with pytest.raises(TypeError, match="BatchTask"):
        batch.run_batch((object(),))  # type: ignore[arg-type]


def test_batch_public_module_has_no_maya_dependency() -> None:
    assert "import maya" not in open(core.batch.__file__, encoding="utf-8").read()
