"""Maya integration coverage for selectable ground sampling and fallback diagnostics."""

import maya.cmds as cmds
import pytest

from retarget_pro.maya_adapter import ground


def test_plane_height_is_sampled_in_current_scene_units_and_tracks_motion() -> None:
    plane, _ = cmds.polyPlane(name="reference_plane", width=10.0, height=10.0)
    first = ground.sample_ground_reference(plane, source_kind="plane")

    assert first.reference is not None
    assert first.reference.source == "maya_plane"
    assert first.reference.height == pytest.approx(0.0)
    assert first.diagnostics == ()

    cmds.move(0.0, 3.5, 0.0, plane, relative=True, objectSpace=True)
    moved = ground.sample_ground_reference(plane, source_kind="plane")
    assert moved.reference is not None
    assert moved.reference.height == pytest.approx(3.5)


def test_reference_object_uses_lowest_world_bound() -> None:
    cube, _ = cmds.polyCube(name="reference_cube", width=2.0, height=2.0, depth=2.0)
    cmds.move(0.0, 5.0, 0.0, cube, relative=True, objectSpace=True)

    sampled = ground.sample_ground_reference(cube, source_kind="object")

    assert sampled.reference is not None
    assert sampled.reference.source == "maya_object"
    assert sampled.reference.height == pytest.approx(4.0)
    assert sampled.reference.node.endswith("reference_cube")


def test_deleted_reference_returns_warning_for_automatic_fallback() -> None:
    missing = ground.sample_ground_reference("|does_not_exist", source_kind="object")

    assert missing.reference is None
    assert len(missing.diagnostics) == 1
    assert missing.diagnostics[0].code == "GROUND_REFERENCE_INVALID"
    assert missing.diagnostics[0].level.value == "warning"


def test_invalid_source_kind_is_blocked_before_maya_sampling() -> None:
    with pytest.raises(ValueError, match="source_kind"):
        ground.sample_ground_reference("|anything", source_kind="mesh")
