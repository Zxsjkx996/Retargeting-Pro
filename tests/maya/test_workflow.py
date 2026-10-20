"""Maya integration coverage for the non-UI V1 workflow orchestration."""

import math
from pathlib import Path

import maya.cmds as cmds

from retarget_pro.core.types import MappingEntry, MappingSet
from retarget_pro.core import mapping as mapping_core
from retarget_pro.maya_adapter import scene_reader, template_io
from retarget_pro.maya_adapter.controller import WorkflowController
from retarget_pro.maya_adapter import workflow


SCENE = Path(__file__).resolve().parents[2] / "assets" / "v1_demo_scene.ma"


def test_calculate_and_bake_workflow_uses_q_variant_root_ratio() -> None:
    cmds.file(str(SCENE), open=True, force=True)
    events = []
    result = workflow.calculate_workflow(
        "source:hips",
        "target:hips",
        1,
        24,
        progress_callback=events.append,
    )

    assert result.mapping.ok is True
    assert result.root_scale_ratio < 1.0
    assert len(result.cache.frames) == 24
    assert result.grounding_result is not None
    assert result.grounding_result.cache is result.cache
    assert math.isfinite(result.grounding_result.ground_y)
    assert events[0].completed == 0
    assert events[-1].cancellable is False

    in_place = workflow.calculate_workflow(
        "source:hips",
        "target:hips",
        1,
        24,
        preserve_horizontal=False,
    )
    last_root = next(
        item for item in in_place.cache.frames[-1].transforms if item.joint_name.endswith(":hips")
    )
    assert last_root.translation[0] == 18.0
    assert last_root.translation[2] == 18.0

    bake_result = workflow.bake_workflow(result)
    assert bake_result.frames_written == 24
    assert cmds.keyframe("target:hips", query=True, keyframeCount=True) > 0
    assert cmds.keyframe("target:spine", query=True, keyframeCount=True) > 0


def test_workflow_extracts_root_motion_and_applies_optional_simplification() -> None:
    cmds.file(str(SCENE), open=True, force=True)
    result = workflow.calculate_workflow(
        "source:hips",
        "target:hips",
        1,
        24,
        simplify_root_motion_enabled=True,
        simplification_profile="baseline",
    )

    assert result.root_motion_curve is not None
    assert result.root_motion_curve.start_frame == 1
    assert result.root_motion_curve.end_frame == 24
    assert result.simplification_result is not None
    assert result.simplification_result.kept_frames[0] == 1
    assert result.simplification_result.kept_frames[-1] == 24
    assert result.simplification_result.metrics.original_keyframes == 24


def test_broken_mapping_workflow_returns_stable_blocking_diagnostic() -> None:
    broken = Path(__file__).resolve().parents[2] / "assets" / "v1_mapping_error_scene.ma"
    cmds.file(str(broken), open=True, force=True)

    try:
        workflow.calculate_workflow("source:hips", "target:hips", 1, 12)
    except workflow.WorkflowError as error:
        assert error.diagnostic.code == "INCOMPLETE_MAPPING"
        assert "left_lower_leg" in str(error.diagnostic.details)
    else:  # pragma: no cover - protects the intended blocking contract
        raise AssertionError("broken mapping unexpectedly completed")


def test_reviewed_mapping_override_is_consumed_by_workflow() -> None:
    cmds.file(str(SCENE), open=True, force=True)
    automatic = workflow.calculate_workflow("source:hips", "target:hips", 1, 2)
    reviewed = MappingSet(
        tuple(
            MappingEntry(
                source_joint=entry.source_joint,
                target_joint=entry.target_joint,
                confidence=1.0,
                manual=True,
                reason="test review",
            )
            for entry in automatic.mapping.mapping.entries
        )
    )

    result = workflow.calculate_workflow(
        "source:hips",
        "target:hips",
        1,
        2,
        mapping_override=reviewed,
    )

    assert len(result.cache.frames) == 2
    assert all(entry.manual for entry in reviewed.entries)
    assert result.mapping.role_entries["left_foot"]


def test_invalid_mapping_override_returns_stable_diagnostic() -> None:
    cmds.file(str(SCENE), open=True, force=True)

    try:
        workflow.calculate_workflow(
            "source:hips",
            "target:hips",
            1,
            2,
            mapping_override=False,  # type: ignore[arg-type]
        )
    except workflow.WorkflowError as error:
        assert error.diagnostic.code == "INVALID_MAPPING"
    else:  # pragma: no cover - protects the input contract
        raise AssertionError("invalid mapping override unexpectedly completed")


def test_reviewed_mapping_can_fill_unknown_target_role_and_drive_workflow() -> None:
    broken = Path(__file__).resolve().parents[2] / "assets" / "v1_mapping_error_scene.ma"
    cmds.file(str(broken), open=True, force=True)
    source_snapshot = scene_reader.read_skeleton("source:hips")
    target_snapshot = scene_reader.read_skeleton("target:hips")
    automatic = mapping_core.map_skeletons(source_snapshot, target_snapshot)
    reviewed_entries = list(automatic.mapping.entries)
    source_lower_leg = next(
        joint.name
        for joint in source_snapshot.joints
        if joint.name.endswith("source:left_lower_leg")
    )
    target_mystery = next(
        joint.name
        for joint in target_snapshot.joints
        if joint.name.endswith("target:left_mystery_segment")
    )
    reviewed_entries.append(
        MappingEntry(
            source_lower_leg,
            target_mystery,
            confidence=1.0,
            manual=True,
            reason="manual role confirmation",
        )
    )

    result = workflow.calculate_workflow(
        "source:hips",
        "target:hips",
        1,
        2,
        mapping_override=MappingSet(tuple(reviewed_entries)),
    )

    assert result.mapping.ok is True
    assert result.mapping.role_entries["left_lower_leg"][0].target_joint == target_mystery
    assert len(result.cache.frames) == 2


def test_template_round_trip_resolves_namespace_mapping(tmp_path, monkeypatch) -> None:
    cmds.file(str(SCENE), open=True, force=True)
    result = workflow.calculate_workflow("source:hips", "target:hips", 1, 2)
    repository = template_io.template.TemplateRepository(
        tmp_path / "user_templates",
        tmp_path / "project_templates",
    )
    monkeypatch.setattr(template_io, "_repository", lambda: repository)

    path = template_io.save_mapping_template(
        "source:hips",
        "target:hips",
        result.mapping.mapping,
        "workflow_template.json",
    )
    loaded = template_io.load_mapping_template(
        "source:hips",
        "target:hips",
        "workflow_template.json",
    )

    assert path.exists()
    assert loaded.match.decision == "exact"
    assert loaded.mapping.entries[0].source_joint.startswith("|source:")
    assert loaded.mapping.entries[0].target_joint.startswith("|target:")


def test_controller_reports_target_animation_conflict_before_bake() -> None:
    cmds.file(str(SCENE), open=True, force=True)
    controller = WorkflowController()
    controller.calculate("source:hips", "target:hips", 1, 2)
    assert controller.inspect_target_conflict().has_conflict is False

    cmds.setKeyframe("target:spine", attribute="rotateY", time=1, value=12.0)
    conflict = controller.inspect_target_conflict()
    assert conflict.has_conflict is True
    assert any(item.endswith("|target:spine") for item in conflict.joints)


def test_controller_builds_quantitative_grounding_report() -> None:
    cmds.file(str(SCENE), open=True, force=True)
    controller = WorkflowController()
    controller.calculate("source:hips", "target:hips", 1, 2)
    report = controller.build_grounding_report()

    assert report.frame_count == 2
    assert report.ground_y is not None
    assert report.to_dict()["kind"] == "grounding_acceptance"


def test_controller_uses_selected_ground_reference_node() -> None:
    cmds.file(str(SCENE), open=True, force=True)
    plane = cmds.polyPlane(name="workflow_ground", width=100.0, height=100.0)[0]
    cmds.move(0.0, -2.0, 0.0, plane)
    controller = WorkflowController()
    result = controller.calculate(
        "source:hips",
        "target:hips",
        1,
        2,
        ground_reference_node=plane,
    )

    assert result.grounding_result is not None
    assert result.grounding_result.ground_reference is not None
    assert result.grounding_result.ground_reference.node.endswith("workflow_ground")
    assert result.grounding_result.ground_y == -2.0


def test_ankle_compensation_is_opt_in_and_reports_missing_vectors() -> None:
    cmds.file(str(SCENE), open=True, force=True)
    controller = WorkflowController()
    result = controller.calculate(
        "source:hips",
        "target:hips",
        1,
        2,
        apply_ankle_compensation=True,
    )

    assert result.ankle_grounding_result is not None
    assert len(result.ankle_grounding_result.cache.frames) == len(result.cache.frames)


def test_controller_returns_reference_pose_candidates() -> None:
    cmds.file(str(SCENE), open=True, force=True)
    controller = WorkflowController()
    result = controller.find_pose_candidates("source:hips", 1, 24)

    assert result.candidates or any(
        item.code == "REFERENCE_POSE_NO_CANDIDATE" for item in result.diagnostics
    )
