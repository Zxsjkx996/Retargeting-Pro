"""Maya smoke tests for zero-keyframe cache preview cleanup."""

from pathlib import Path

import maya.cmds as cmds
import pytest

from retarget_pro.core.types import CacheFrame, FrameTransform, RetargetCache
from retarget_pro.maya_adapter import preview


DEMO_SCENE = Path(__file__).resolve().parents[2] / "assets" / "demo_scene.ma"


def _preview_cache() -> RetargetCache:
    return RetargetCache(
        frames=(
            CacheFrame(
                frame=1,
                transforms=(
                    FrameTransform(
                        "target:hips",
                        (0.0, 0.0, 0.0),
                        (0.0, 0.0, 0.0),
                    ),
                    FrameTransform(
                        "target:spine",
                        (0.0, 0.0, 0.0),
                        (0.0, 0.0, 0.0),
                    ),
                ),
            ),
            CacheFrame(
                frame=2,
                transforms=(
                    FrameTransform(
                        "target:hips",
                        (0.0, 0.0, 0.5),
                        (2.0, 0.0, 0.0),
                    ),
                    FrameTransform(
                        "target:spine",
                        (0.25, 0.0, 0.0),
                        (99.0, 99.0, 99.0),
                    ),
                ),
            ),
        )
    )


def test_preview_switches_frames_without_keys_and_cleans_duplicate_callbacks(monkeypatch) -> None:
    cmds.file(str(DEMO_SCENE), open=True, force=True)
    target_joints = ("target:hips", "target:spine")
    key_counts_before = {
        joint: int(cmds.keyframe(joint, query=True, keyframeCount=True) or 0)
        for joint in target_joints
    }
    original_rotate = {
        joint: tuple(float(value) for value in cmds.getAttr("{}.rotate".format(joint))[0])
        for joint in target_joints
    }
    original_translate = tuple(
        float(value) for value in cmds.getAttr("target:hips.translate")[0]
    )
    callbacks: dict[int, object] = {}
    killed: list[int] = []
    next_id = 100

    def fake_script_job(*args, **kwargs):
        nonlocal next_id
        if "exists" in kwargs:
            return int(kwargs["exists"]) in callbacks
        if "kill" in kwargs:
            killed.append(int(kwargs["kill"]))
            callbacks.pop(int(kwargs["kill"]), None)
            return None
        callback_id = next_id
        next_id += 1
        callbacks[callback_id] = args or kwargs
        return callback_id

    monkeypatch.setattr(preview.cmds, "scriptJob", fake_script_job)
    controller = preview.PreviewController(
        _preview_cache(),
        root_joint="target:hips",
        frame_provider=lambda: 2,
    )
    controller.start()
    controller.start()
    assert controller.active is True
    assert len(callbacks) == 1
    assert killed == [100]

    assert cmds.getAttr("target:hips.rotateZ") == pytest.approx(28.6478897565)
    assert cmds.getAttr("target:hips.translateX") == pytest.approx(2.0)
    assert cmds.getAttr("target:spine.translateX") == pytest.approx(0.0)
    controller.stop()

    assert controller.active is False
    assert controller.script_job_id is None
    assert len(callbacks) == 0
    assert killed == [100, 101]
    assert {
        joint: int(cmds.keyframe(joint, query=True, keyframeCount=True) or 0)
        for joint in target_joints
    } == key_counts_before
    for joint in target_joints:
        assert tuple(
            float(value) for value in cmds.getAttr("{}.rotate".format(joint))[0]
        ) == pytest.approx(original_rotate[joint])
    assert tuple(
        float(value) for value in cmds.getAttr("target:hips.translate")[0]
    ) == pytest.approx(original_translate)
