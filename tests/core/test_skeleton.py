import inspect
import json
from pathlib import Path

import pytest

from retarget_pro.core import skeleton
from retarget_pro.core.types import JointSpec, SkeletonSnapshot


FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "skeletons"


def _load_fixture(name: str) -> tuple[SkeletonSnapshot, dict[str, tuple[str, ...]]]:
    payload = json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))
    joints = tuple(
        JointSpec(
            name=item["name"],
            parent=item["parent"],
            length=item["length"],
            has_animation=item.get("has_animation", False),
            scale=tuple(item.get("scale", (1.0, 1.0, 1.0))),
            shear=tuple(item.get("shear", (0.0, 0.0, 0.0))),
        )
        for item in payload["joints"]
    )
    roles = {
        role: tuple(value if isinstance(value, list) else (value,))
        for role, value in payload["roles"].items()
    }
    snapshot = SkeletonSnapshot(
        root_name=payload["root"],
        joints=joints,
        scene_unit=payload["scene_unit"],
        up_axis=payload["up_axis"],
        has_animation=any(joint.has_animation for joint in joints),
    )
    return snapshot, roles


def test_skeleton_module_is_maya_and_qt_independent() -> None:
    source = inspect.getsource(skeleton)
    assert "import maya" not in source
    assert "PySide" not in source


def test_hierarchy_traversal_preserves_lengths_animation_and_auxiliary_bones() -> None:
    snapshot, roles = _load_fixture("auxiliary_bones.json")
    hierarchy = skeleton.SkeletonHierarchy(snapshot)

    assert hierarchy.children("left_upper_leg") == (
        "left_leg_twist",
        "left_lower_leg",
    )
    assert hierarchy.ancestors("left_foot") == (
        "left_lower_leg",
        "left_upper_leg",
        "hips",
    )
    assert hierarchy.descendants("left_upper_leg") == (
        "left_leg_twist",
        "left_lower_leg",
        "left_foot",
    )
    assert hierarchy.joint("left_upper_leg").length == 40.0
    assert hierarchy.joint("hips").has_animation is True
    assert skeleton.validate_skeleton(snapshot, roles)["ok"] is True


def test_complete_fixture_passes_without_optional_warnings() -> None:
    snapshot, roles = _load_fixture("complete_biped.json")
    result = skeleton.validate_skeleton(snapshot, roles)

    assert result["ok"] is True
    assert result["warnings"] == []
    assert result["data"]["joint_count"] == 18


def test_missing_required_joint_is_blocking() -> None:
    snapshot, roles = _load_fixture("missing_required.json")
    result = skeleton.validate_skeleton(snapshot, roles)

    assert result["ok"] is False
    assert result["error"]["level"] == "blocking"
    assert result["error"]["code"] == "REQUIRED_JOINTS_MISSING"
    assert result["error"]["details"]["missing_roles"] == ["right_foot"]


def test_missing_optional_joints_report_degraded_features() -> None:
    snapshot, roles = _load_fixture("missing_optional.json")
    result = skeleton.validate_skeleton(snapshot, roles)

    assert result["ok"] is True
    assert result["warnings"][0]["code"] == "OPTIONAL_JOINTS_MISSING"
    degraded = result["warnings"][0]["details"]["degraded_features"]
    assert "upper_body_retarget" in degraded
    assert "head_retarget" in degraded
    assert "foot_contact_precision" in degraded


@pytest.mark.parametrize(
    ("up_axis", "scale", "shear", "error_code"),
    [
        ("Z", (1.0, 1.0, 1.0), (0.0, 0.0, 0.0), "UNSUPPORTED_UP_AXIS"),
        ("Y", (-1.0, -1.0, -1.0), (0.0, 0.0, 0.0), "NEGATIVE_SCALE"),
        ("Y", (1.0, 2.0, 1.0), (0.0, 0.0, 0.0), "NON_UNIFORM_SCALE"),
        ("Y", (1.0, 1.0, 1.0), (0.0, 0.1, 0.0), "SHEAR_NOT_SUPPORTED"),
    ],
)
def test_unsupported_transform_inputs_are_blocking(
    up_axis: str,
    scale: tuple[float, float, float],
    shear: tuple[float, float, float],
    error_code: str,
) -> None:
    snapshot, roles = _load_fixture("missing_optional.json")
    first = snapshot.joints[0]
    joints = (
        JointSpec(
            first.name,
            first.parent,
            first.length,
            first.has_animation,
            scale,
            shear,
        ),
        *snapshot.joints[1:],
    )
    changed = SkeletonSnapshot(
        snapshot.root_name,
        joints,
        snapshot.scene_unit,
        up_axis,
        snapshot.has_animation,
    )

    result = skeleton.validate_skeleton(changed, roles)
    assert result["ok"] is False
    assert result["error"]["code"] == error_code
