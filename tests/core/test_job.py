import inspect
import time

import pytest

from retarget_pro.core import job, math3d
from retarget_pro.core.types import (
    JointSpec,
    MappingEntry,
    MappingSet,
    ProgressStage,
    ReferencePose,
    SkeletonSnapshot,
)


def _job_fixture(
    joint_count: int = 2,
) -> tuple[
    job.RetargetJob,
    ReferencePose,
    ReferencePose,
    dict[int, dict[str, tuple[float, ...]]],
]:
    source_names = tuple("source:joint{}".format(index) for index in range(joint_count))
    target_names = tuple("target:joint{}".format(index) for index in range(joint_count))
    source_joints = tuple(
        JointSpec(name=name, parent=source_names[index - 1] if index else None)
        for index, name in enumerate(source_names)
    )
    target_joints = tuple(
        JointSpec(name=name, parent=target_names[index - 1] if index else None)
        for index, name in enumerate(target_names)
    )
    source_snapshot = SkeletonSnapshot("source:joint0", source_joints)
    target_snapshot = SkeletonSnapshot("target:joint0", target_joints)
    mapping = MappingSet(
        entries=tuple(
            MappingEntry(source, target, confidence=1.0)
            for source, target in zip(source_names, target_names)
        )
    )
    identity = math3d.identity_matrix()
    source_reference = ReferencePose(frame=1, matrices={name: identity for name in source_names})
    target_reference = ReferencePose(frame=1, matrices={name: identity for name in target_names})
    source_frames = {
        frame: {
            name: math3d.translation_matrix((float(frame), 0.0, 0.0))
            for name in source_names
        }
        for frame in (1, 2, 3)
    }
    return (
        job.RetargetJob(
            source_snapshot,
            target_snapshot,
            mapping,
            config=job.JobConfig(root_joint="source:joint0"),
        ),
        source_reference,
        target_reference,
        source_frames,
    )


def test_job_is_maya_independent_and_repeated_runs_are_deterministic() -> None:
    assert "import maya" not in inspect.getsource(job)
    first_job, source_reference, target_reference, source_frames = _job_fixture()
    second_job, _, _, _ = _job_fixture()

    first = first_job.run(source_reference, target_reference, source_frames)
    second = second_job.run(source_reference, target_reference, source_frames)

    assert first.cache is not None
    assert first.to_dict() == second.to_dict()
    assert first_job.state == job.JobState.COMPLETED


def test_job_cancellation_discards_partial_cache_and_checks_at_configured_interval() -> None:
    current_job, source_reference, target_reference, source_frames = _job_fixture()
    current_job.config = job.JobConfig(cancel_check_interval=2, root_joint="source:joint0")
    checks = 0

    def cancel_after_first_check() -> bool:
        nonlocal checks
        checks += 1
        return checks >= 2

    result = current_job.run(
        source_reference,
        target_reference,
        source_frames,
        cancel_requested=cancel_after_first_check,
    )

    assert result.cancelled is True
    assert result.cache is None
    assert result.diagnostics[0].code == "JOB_CANCELLED"
    assert current_job.state == job.JobState.CANCELLED
    assert checks == 2


def test_job_returns_stable_input_diagnostic() -> None:
    current_job, _, target_reference, source_frames = _job_fixture()

    result = current_job.run(None, target_reference, source_frames)  # type: ignore[arg-type]

    assert result.cache is None
    assert result.diagnostics[0].code == "JOB_INPUT_INVALID"
    assert current_job.state == job.JobState.FAILED


def test_job_reports_calculation_progress_without_ui_dependencies() -> None:
    current_job, source_reference, target_reference, source_frames = _job_fixture()
    events = []
    result = current_job.run(
        source_reference,
        target_reference,
        source_frames,
        progress_callback=events.append,
    )

    assert result.cache is not None
    assert [event.stage for event in events] == [ProgressStage.CALCULATING] * 5
    assert [event.completed for event in events] == [0, 1, 2, 3, 3]
    assert events[-1].cancellable is False


def test_240_frame_40_joint_core_job_baseline() -> None:
    current_job, source_reference, target_reference, _ = _job_fixture(joint_count=40)
    source_names = tuple("source:joint{}".format(index) for index in range(40))
    source_frames = {
        frame: {
            name: math3d.translation_matrix((float(frame), 0.0, 0.0))
            for name in source_names
        }
        for frame in range(1, 241)
    }

    started = time.perf_counter()
    result = current_job.run(source_reference, target_reference, source_frames)
    elapsed = time.perf_counter() - started

    print("RETARGET_JOB_BASELINE|frames=240|joints=40|seconds={:.6f}".format(elapsed))
    assert result.cache is not None
    assert len(result.cache.frames) == 240
    assert elapsed < 5.0
