"""Maya integration coverage for skeleton scans and reference-frame sampling."""

from pathlib import Path

import maya.cmds as cmds
import pytest

from retarget_pro.maya_adapter import scene_reader


DEMO_SCENE = Path(__file__).resolve().parents[2] / "assets" / "demo_scene.ma"


@pytest.fixture
def demo_scene() -> None:
    """Open the repository demo scene in the protected standalone session."""
    cmds.file(str(DEMO_SCENE), open=True, force=True)


def test_scan_reports_two_hierarchies_and_animation_state(demo_scene: None) -> None:
    snapshots = scene_reader.scan_skeletons()

    assert tuple(snapshot.root_name for snapshot in snapshots) == (
        "|source:hips",
        "|target:hips",
    )
    assert tuple(len(snapshot.joints) for snapshot in snapshots) == (8, 8)
    assert snapshots[0].has_animation is True
    assert snapshots[1].has_animation is True
    assert snapshots[0].scene_unit == "cm"
    assert snapshots[0].up_axis == "Y"
    assert snapshots[0].joints[0].scale == (1.0, 1.0, 1.0)
    assert snapshots[0].joints[0].shear == (0.0, 0.0, 0.0)


def test_joint_sampling_converts_matrices_and_restores_time(demo_scene: None) -> None:
    cmds.currentTime(13, edit=True)

    samples = scene_reader.sample_joint_transforms("source:hips", 25)

    assert cmds.currentTime(query=True) == pytest.approx(13.0)
    assert len(samples) == 8
    hips = samples[0]
    assert hips.joint_name == "|source:hips"
    assert hips.frame == 25
    assert hips.world_matrix[3] == pytest.approx(hips.translation[0])
    assert hips.world_matrix[7] == pytest.approx(hips.translation[1])
    assert hips.world_matrix[12] == pytest.approx(0.0)
    assert hips.rotate_order == "xyz"
    assert hips.joint_orient == pytest.approx((0.0, 0.0, 0.0))
    assert hips.rotate_axis == pytest.approx((0.0, 0.0, 0.0))


def test_independent_reference_frames_restore_time_on_success(demo_scene: None) -> None:
    cmds.currentTime(11, edit=True)

    source_pose, target_pose = scene_reader.sample_reference_poses(
        "source:hips",
        1,
        "target:hips",
        25,
    )

    assert source_pose.frame == 1
    assert target_pose.frame == 25
    assert len(source_pose.matrices) == 8
    assert len(target_pose.matrices) == 8
    assert cmds.currentTime(query=True) == pytest.approx(11.0)


def test_sampling_restores_time_on_failure_and_cancellation(demo_scene: None) -> None:
    cmds.currentTime(17, edit=True)
    original_sampler = scene_reader._sample_joint

    def fail_after_time_change(joint_name: str, frame: int) -> object:
        raise RuntimeError("forced sampling failure")

    scene_reader._sample_joint = fail_after_time_change  # type: ignore[assignment]
    try:
        with pytest.raises(RuntimeError, match="forced sampling failure"):
            scene_reader.sample_joint_transforms("source:hips", 30)
    finally:
        scene_reader._sample_joint = original_sampler

    assert cmds.currentTime(query=True) == pytest.approx(17.0)

    checks = iter((False, True))
    with pytest.raises(scene_reader.SceneReadCancelled) as exc_info:
        scene_reader.sample_reference_poses(
            "source:hips",
            1,
            "target:hips",
            25,
            cancel_requested=lambda: next(checks),
        )

    assert exc_info.value.diagnostic.code == "SCENE_READ_CANCELLED"
    assert cmds.currentTime(query=True) == pytest.approx(17.0)
