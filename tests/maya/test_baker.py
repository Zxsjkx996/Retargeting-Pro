"""Maya integration tests for atomic cache baking and target animation protection."""

import maya.cmds as cmds
import pytest

from retarget_pro.core.types import CacheFrame, FrameTransform, RetargetCache
from retarget_pro.maya_adapter import baker


def _make_target() -> tuple[str, str]:
    cmds.file(new=True, force=True)
    root = cmds.joint(name="target_root", position=(0.0, 0.0, 0.0))
    child = cmds.joint(name="target_spine", position=(0.0, 10.0, 0.0))
    cmds.select(clear=True)
    return root, child


def _cache(root: str, child: str, frames: tuple[int, ...] = (1, 2, 3)) -> RetargetCache:
    return RetargetCache(
        frames=tuple(
            CacheFrame(
                frame=frame,
                transforms=(
                    FrameTransform(root, (0.0, 0.0, 0.1 * frame), (float(frame), 0.0, 0.0)),
                    FrameTransform(child, (0.0, 0.1 * frame, 0.0), (99.0, 99.0, 99.0)),
                ),
            )
            for frame in frames
        )
    )


def test_bake_writes_cache_and_euler_filters_once(monkeypatch) -> None:
    root, child = _make_target()
    calls: list[dict[str, object]] = []
    progress = []
    original_filter = baker.cmds.filterCurve

    def record_filter(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return original_filter(*args, **kwargs)

    monkeypatch.setattr(baker.cmds, "filterCurve", record_filter)
    result = baker.bake_cache(
        _cache(root, child),
        root_joint=root,
        progress_callback=progress.append,
    )

    assert result.frames_written == 3
    assert result.joints_written == 2
    assert result.euler_filtered is True
    assert [event.completed for event in progress] == [0, 1, 2, 3, 3]
    assert progress[-1].cancellable is False
    assert len(calls) == 1
    assert (
        cmds.keyframe(root, query=True, attribute="rotateZ", time=(1, 3), keyframeCount=True)
        == 3
    )
    assert (
        cmds.keyframe(root, query=True, attribute="translateX", time=(1, 3), keyframeCount=True)
        == 3
    )
    assert (cmds.keyframe(child, query=True, attribute="translateX", keyframeCount=True) or 0) == 0
    cmds.undo()
    assert (cmds.keyframe(root, query=True, keyframeCount=True) or 0) == 0
    assert (cmds.keyframe(child, query=True, keyframeCount=True) or 0) == 0


def test_existing_animation_blocks_unless_replacement_is_explicit() -> None:
    root, child = _make_target()
    cmds.setKeyframe(root, attribute="rotateX", time=(1, 4), value=7.0)
    with pytest.raises(baker.BakeError) as error:
        baker.bake_cache(_cache(root, child), root_joint=root)
    assert error.value.diagnostic.code == "TARGET_ANIMATION_CONFLICT"
    assert cmds.keyframe(root, query=True, attribute="rotateX", keyframeCount=True) == 2


def test_replacement_preserves_keys_outside_selected_range() -> None:
    root, child = _make_target()
    cmds.setKeyframe(root, attribute="rotateX", time=1, value=11.0)
    cmds.setKeyframe(root, attribute="rotateX", time=4, value=44.0)
    result = baker.bake_cache(
        _cache(root, child, frames=(1, 2, 3)),
        root_joint=root,
        replace_existing=True,
    )

    assert result.frames_written == 3
    assert (
        cmds.keyframe(root, query=True, attribute="rotateX", time=(4, 4), valueChange=True)
        == [44.0]
    )
    assert (
        cmds.keyframe(root, query=True, attribute="rotateZ", time=(1, 3), keyframeCount=True)
        == 3
    )


def test_mid_bake_failure_rolls_back_all_written_keys(monkeypatch) -> None:
    root, child = _make_target()
    original_set_keyframe = baker.cmds.setKeyframe
    calls = 0

    def fail_on_fourth(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 4:
            raise RuntimeError("injected bake failure")
        return original_set_keyframe(*args, **kwargs)

    monkeypatch.setattr(baker.cmds, "setKeyframe", fail_on_fourth)
    with pytest.raises(baker.BakeError) as error:
        baker.bake_cache(_cache(root, child), root_joint=root)
    assert error.value.diagnostic.code == "BAKE_FAILED"
    assert (cmds.keyframe(root, query=True, keyframeCount=True) or 0) == 0
    assert (cmds.keyframe(child, query=True, keyframeCount=True) or 0) == 0


def test_bake_filters_only_root_frames_when_requested() -> None:
    root, child = _make_target()
    result = baker.bake_cache(
        _cache(root, child),
        root_joint=root,
        root_keyframes=(1, 3),
    )

    assert result.frames_written == 3
    assert cmds.keyframe(root, query=True, attribute="rotateZ", time=(1, 3), keyframeCount=True) == 2
    assert cmds.keyframe(root, query=True, attribute="translateX", time=(1, 3), keyframeCount=True) == 2
    assert cmds.keyframe(child, query=True, attribute="rotateY", time=(1, 3), keyframeCount=True) == 3


def test_cancelled_bake_rolls_back_partial_keys() -> None:
    root, child = _make_target()
    with pytest.raises(baker.BakeError) as error:
        baker.bake_cache(
            _cache(root, child),
            root_joint=root,
            cancel_check=lambda: True,
        )
    assert error.value.diagnostic.code == "BAKE_CANCELLED"
    assert (cmds.keyframe(root, query=True, keyframeCount=True) or 0) == 0
    assert (cmds.keyframe(child, query=True, keyframeCount=True) or 0) == 0
