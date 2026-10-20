"""End-to-end checks for the long 120 FPS V1 manual-validation asset."""

from pathlib import Path

import maya.cmds as cmds

from retarget_pro.maya_adapter import file_io, preview, workflow


SCENE = Path(__file__).resolve().parents[2] / "assets" / "v1_120fps_demo_scene.ma"


def test_long_asset_has_expected_rate_range_and_different_joint_counts() -> None:
    """Verify the generated scene is suitable for the long manual test."""
    cmds.file(str(SCENE), open=True, force=True)

    assert cmds.currentUnit(query=True, time=True) == "120fps"
    assert cmds.playbackOptions(query=True, min=True) == 1.0
    assert cmds.playbackOptions(query=True, max=True) == 1200.0
    assert len(cmds.ls("source:*", type="joint")) == 21
    assert len(cmds.ls("target:*", type="joint")) == 15
    assert cmds.keyframe(
        "source:hips", query=True, attribute="translateZ", keyframeCount=True
    ) == 21
    assert cmds.keyframe("target:hips", query=True, keyframeCount=True) in (None, 0)


def test_long_asset_runs_preview_bake_undo_export_and_reimport(tmp_path, monkeypatch) -> None:
    """Exercise the complete non-UI workflow while preserving the preview no-key contract."""
    cmds.file(str(SCENE), open=True, force=True)
    result = workflow.calculate_workflow(
        "source:hips",
        "target:hips",
        1,
        1200,
        source_reference_frame=1,
        target_reference_frame=1,
    )
    assert len(result.cache.frames) == 1200
    assert result.root_scale_ratio < 1.0

    callback_ids: dict[int, object] = {}
    next_id = 1

    def fake_script_job(*args, **kwargs):
        nonlocal next_id
        if "exists" in kwargs:
            return int(kwargs["exists"]) in callback_ids
        if "kill" in kwargs:
            callback_ids.pop(int(kwargs["kill"]), None)
            return None
        callback_ids[next_id] = args or kwargs
        next_id += 1
        return next_id - 1

    monkeypatch.setattr(preview.cmds, "scriptJob", fake_script_job)
    key_count_before = int(cmds.keyframe("target:hips", query=True, keyframeCount=True) or 0)
    controller = preview.PreviewController(
        result.cache,
        root_joint=result.target_root,
        frame_provider=lambda: 600,
    )
    controller.start()
    controller.apply_frame(600)
    assert int(cmds.keyframe("target:hips", query=True, keyframeCount=True) or 0) == key_count_before
    controller.stop()
    assert controller.active is False
    assert callback_ids == {}

    bake_result = workflow.bake_workflow(result)
    assert bake_result.frames_written == 1200
    assert cmds.keyframe("target:hips", query=True, keyframeCount=True) > 0
    cmds.undo()
    assert int(cmds.keyframe("target:hips", query=True, keyframeCount=True) or 0) == key_count_before

    workflow.bake_workflow(result)
    output_path = tmp_path / "v1_120fps_retargeted.fbx"
    export_result = workflow.export_workflow(result, output_path)
    assert Path(export_result.output_path).is_file()

    imported = file_io.import_fbx(export_result.output_path)
    assert imported.root_joints
    assert cmds.keyframe(imported.root_joints[0], query=True, keyframeCount=True) > 0
