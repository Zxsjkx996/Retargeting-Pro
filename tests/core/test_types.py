import inspect
import json

import pytest

from retarget_pro.core import types


def test_types_is_maya_and_qt_independent() -> None:
    source = inspect.getsource(types)
    assert "import maya" not in source
    assert "PySide" not in source


def test_diagnostic_levels_and_result_shapes_are_stable() -> None:
    diagnostic = types.Diagnostic.blocking(
        "MISSING_ROOT",
        "Root joint is missing.",
        {"joint": "hips"},
    )
    assert diagnostic.level is types.DiagnosticLevel.BLOCKING
    assert diagnostic.to_dict() == {
        "level": "blocking",
        "code": "MISSING_ROOT",
        "message": "Root joint is missing.",
        "details": {"joint": "hips"},
    }
    assert types.error_result(diagnostic) == {
        "ok": False,
        "error": diagnostic.to_dict(),
    }
    assert types.success_result({"count": 1}) == {
        "ok": True,
        "data": {"count": 1},
        "warnings": [],
    }


def test_invalid_diagnostic_level_and_non_serializable_details_fail() -> None:
    with pytest.raises(ValueError, match="level"):
        types.Diagnostic("fatal", "BAD", "bad")  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="JSON serializable"):
        types.Diagnostic.info("BAD_DETAILS", "bad", {"value": object()})


def test_diagnostic_summary_groups_levels_and_progress_events_are_serializable() -> None:
    diagnostics = types.DiagnosticSummary(
        diagnostics=(
            types.Diagnostic.warning("WARN", "warning"),
            types.Diagnostic.info("INFO", "info"),
            types.Diagnostic.blocking("BLOCK", "blocking"),
        )
    )
    assert diagnostics.can_continue is False
    assert [item.code for item in diagnostics.blocking] == ["BLOCK"]
    assert [item.code for item in diagnostics.warnings] == ["WARN"]
    assert [item.code for item in diagnostics.info] == ["INFO"]
    assert diagnostics.to_dict()["warnings"][0]["code"] == "WARN"

    event = types.ProgressEvent(types.ProgressStage.CALCULATING, 2, 4, "Working")
    assert event.fraction == 0.5
    assert event.to_dict()["stage"] == "calculating"
    with pytest.raises(ValueError, match="progress values"):
        types.ProgressEvent(types.ProgressStage.BAKING, 5, 4)


def test_core_contracts_round_trip_through_json() -> None:
    joint = types.JointSpec(
        name="source:hips",
        parent=None,
        length=1.25,
        has_animation=True,
    )
    snapshot = types.SkeletonSnapshot(
        root_name="source:hips",
        joints=(joint,),
        scene_unit="cm",
        up_axis="Y",
    )
    mapping = types.MappingEntry(
        source_joint="source:hips",
        target_joint="target:hips",
        confidence=0.95,
        manual=True,
    )
    mapping_set = types.MappingSet(entries=(mapping,))
    transform = types.FrameTransform(
        joint_name="target:hips",
        rotation=(0.0, 0.0, 0.0),
        translation=(1.0, 2.0, 3.0),
    )
    cache = types.RetargetCache(
        frames=(types.CacheFrame(frame=1, transforms=(transform,)),),
    )
    joint_sample = types.JointTransformSample(
        frame=1,
        joint_name="source:hips",
        parent=None,
        world_matrix=(
            1.0, 0.0, 0.0, 2.0,
            0.0, 1.0, 0.0, 3.0,
            0.0, 0.0, 1.0, 4.0,
            0.0, 0.0, 0.0, 1.0,
        ),
        local_matrix=(
            1.0, 0.0, 0.0, 2.0,
            0.0, 1.0, 0.0, 3.0,
            0.0, 0.0, 1.0, 4.0,
            0.0, 0.0, 0.0, 1.0,
        ),
        translation=(2.0, 3.0, 4.0),
        rotation=(0.0, 0.0, 0.0),
        scale=(1.0, 1.0, 1.0),
        shear=(0.0, 0.0, 0.0),
        joint_orient=(0.0, 0.0, 0.0),
        rotate_axis=(0.0, 0.0, 0.0),
        rotate_order="xyz",
        has_animation=True,
    )
    payload = {
        "snapshot": snapshot.to_dict(),
        "mapping": mapping_set.to_dict(),
        "cache": cache.to_dict(),
        "joint_sample": joint_sample.to_dict(),
        "contract": types.TransformContract().to_dict(),
        "offsets": types.OffsetSettings().to_dict(),
    }
    json.dumps(payload)
    assert payload["snapshot"]["root_name"] == "source:hips"
    assert payload["mapping"]["entries"][0]["manual"] is True
    assert payload["cache"]["frames"][0]["transforms"][0]["translation"] == [1.0, 2.0, 3.0]
    assert payload["joint_sample"]["world_matrix"][3] == 2.0


def test_contract_rejects_invalid_required_values() -> None:
    with pytest.raises(ValueError, match="confidence"):
        types.MappingEntry("source", "target", confidence=1.1)
    entry = types.MappingEntry("source", "target", confidence=1.0)
    with pytest.raises(ValueError, match="source joints"):
        types.MappingSet(entries=(entry, entry))
    with pytest.raises(ValueError, match="scene_unit"):
        types.SkeletonSnapshot("root", (), scene_unit="meters")
    with pytest.raises(ValueError, match="rotate_order"):
        types.JointTransformSample(
            1,
            "root",
            None,
            (1.0,) * 16,
            (1.0,) * 16,
            (0.0, 0.0, 0.0),
            (0.0, 0.0, 0.0),
            (1.0, 1.0, 1.0),
            (0.0, 0.0, 0.0),
            (0.0, 0.0, 0.0),
            (0.0, 0.0, 0.0),
            "bad",
        )
    with pytest.raises(ValueError, match="matrix_layout"):
        types.TransformContract(matrix_layout="column-major")  # type: ignore[arg-type]
