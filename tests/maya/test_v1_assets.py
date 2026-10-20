"""Smoke checks for the generated V1 manual-validation Maya scenes."""

from pathlib import Path

import maya.cmds as cmds


ASSET_DIR = Path(__file__).resolve().parents[2] / "assets"
NORMAL_SCENE = ASSET_DIR / "v1_demo_scene.ma"
BROKEN_SCENE = ASSET_DIR / "v1_mapping_error_scene.ma"


def test_v1_demo_scene_contains_normal_and_q_skeletons_with_three_animation_segments() -> None:
    cmds.file(str(NORMAL_SCENE), open=True, force=True)

    assert cmds.objExists("source:hips")
    assert cmds.objExists("target:hips")
    assert len(cmds.ls("source:*", type="joint")) >= 20
    assert len(cmds.ls("target:*", type="joint")) >= 20
    assert cmds.playbackOptions(query=True, min=True) == 1.0
    assert cmds.playbackOptions(query=True, max=True) == 360.0
    assert (
        cmds.keyframe("source:hips", query=True, attribute="translateZ", keyframeCount=True)
        >= 10
    )
    assert cmds.keyframe("source:right_upper_arm", query=True, keyframeCount=True) >= 10
    assert cmds.keyframe("target:hips", query=True, keyframeCount=True) in (None, 0)


def test_v1_mapping_error_scene_has_intentionally_unmatched_target_joint() -> None:
    cmds.file(str(BROKEN_SCENE), open=True, force=True)

    assert cmds.objExists("source:hips")
    assert cmds.objExists("target:left_mystery_segment")
    assert not cmds.objExists("target:left_lower_leg")
