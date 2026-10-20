"""Maya integration coverage for selection, visibility, and target conflicts."""

import maya.cmds as cmds
import pytest

from retarget_pro.maya_adapter import selection


def _make_two_skeletons() -> tuple[str, str]:
    cmds.file(new=True, force=True)
    source = cmds.joint(name="source_root", position=(0.0, 0.0, 0.0))
    cmds.joint(name="source_spine", position=(0.0, 10.0, 0.0))
    cmds.select(clear=True)
    target = cmds.joint(name="target_root", position=(20.0, 0.0, 0.0))
    cmds.joint(name="target_spine", position=(20.0, 10.0, 0.0))
    cmds.select(clear=True)
    cmds.setKeyframe(source, attribute="translateX", time=(1, 24), value=0.0)
    cmds.setKeyframe(source, attribute="translateX", time=24, value=5.0)
    return source, target


def test_scene_recommendation_and_visibility_preserve_source_animation() -> None:
    source, target = _make_two_skeletons()
    recommendations = selection.recommend_scene_skeletons(
        {"|source_root": True, "|target_root": True},
    )

    assert recommendations.source_root == "|source_root"
    assert recommendations.target_root == "|target_root"
    key_count_before = cmds.keyframe(source, query=True, keyframeCount=True)

    previous_visibility = selection.hide_source_skeleton(source)
    assert previous_visibility is True
    assert cmds.getAttr(source + ".visibility") is False
    selection.set_skeleton_visibility(source, True)
    assert cmds.getAttr(source + ".visibility") is True
    assert cmds.keyframe(source, query=True, keyframeCount=True) == key_count_before
    assert cmds.getAttr(target + ".visibility") is True


def test_target_animation_conflict_is_blocking_until_explicit_replacement() -> None:
    _, target = _make_two_skeletons()
    cmds.setKeyframe(target, attribute="translateY", time=(1, 24), value=0.0)
    cmds.setKeyframe(target, attribute="translateY", time=24, value=3.0)

    conflict = selection.inspect_target_animation(target, 1, 24)
    assert conflict.has_conflict is True
    assert any("translateY" in channel for channel in conflict.channels)
    with pytest.raises(selection.SelectionAdapterError) as error:
        selection.require_target_animation_clear(target, 1, 24)
    assert error.value.diagnostic.code == "TARGET_ANIMATION_CONFLICT"

    allowed = selection.require_target_animation_clear(target, 1, 24, replace_existing=True)
    assert allowed.has_conflict is True
    assert selection.inspect_target_animation(target, 30, 40).has_conflict is False


def test_invalid_target_frame_range_is_blocking() -> None:
    _, target = _make_two_skeletons()
    with pytest.raises(selection.SelectionAdapterError) as error:
        selection.inspect_target_animation(target, 24, 1)
    assert error.value.diagnostic.code == "INVALID_FRAME_RANGE"
