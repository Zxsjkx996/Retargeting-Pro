import inspect
import json
from pathlib import Path

import pytest

from retarget_pro.core import mapping
from retarget_pro.core.types import JointSpec, MappingEntry, SkeletonSnapshot


FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "skeletons"


def _load_snapshot(filename: str, namespace: str) -> SkeletonSnapshot:
    payload = json.loads((FIXTURE_DIR / filename).read_text(encoding="utf-8"))
    joints = []
    for item in payload["joints"]:
        name = "{}:{}".format(namespace, item["name"])
        parent = item["parent"]
        joints.append(
            JointSpec(
                name=name,
                parent="{}:{}".format(namespace, parent) if parent else None,
                length=item["length"],
                has_animation=item.get("has_animation", False),
            )
        )
    return SkeletonSnapshot(
        root_name="{}:{}".format(namespace, payload["root"]),
        joints=tuple(joints),
        scene_unit=payload["scene_unit"],
        up_axis=payload["up_axis"],
        has_animation=any(joint.has_animation for joint in joints),
    )


def test_mapping_is_an_importable_maya_independent_scaffold() -> None:
    assert mapping.__name__ == "retarget_pro.core.mapping"
    assert "import maya" not in inspect.getsource(mapping)


def test_complete_biped_maps_required_roles_and_explains_each_entry() -> None:
    source = _load_snapshot("complete_biped.json", "source")
    target = _load_snapshot("complete_biped.json", "target")

    result = mapping.map_skeletons(source, target)

    assert result.ok is True
    for role in (
        "hips",
        "spine",
        "left_upper_leg",
        "left_lower_leg",
        "left_foot",
        "right_upper_leg",
        "right_lower_leg",
        "right_foot",
    ):
        assert result.role_entries[role]
    assert all(entry.reason for entry in result.mapping.entries)
    assert result.mapping.entries[0].to_dict()["reason"]


def test_auxiliary_bones_are_excluded_and_primary_candidate_is_selected() -> None:
    source = _load_snapshot("auxiliary_bones.json", "source")
    target = _load_snapshot("auxiliary_bones.json", "target")

    result = mapping.auto_map(source, target)
    mapped_sources = {entry.source_joint for entry in result.mapping.entries}

    assert "source:left_leg_twist" not in mapped_sources
    assert "source:left_lower_leg" in mapped_sources
    assert all("auxiliary_excluded=true" in entry.reason for entry in result.mapping.entries)


def test_aliases_and_missing_required_roles_are_reported() -> None:
    source = SkeletonSnapshot(
        "src:pelvis",
        (
            JointSpec("src:pelvis", None, length=1.0),
            JointSpec("src:L_Thigh", "src:pelvis", length=30.0),
            JointSpec("src:L_Shin", "src:L_Thigh", length=30.0),
            JointSpec("src:L_Ankle", "src:L_Shin", length=8.0),
        ),
    )
    target = SkeletonSnapshot(
        "dst:hips",
        (
            JointSpec("dst:hips", None, length=1.0),
            JointSpec("dst:left_upper_leg", "dst:hips", length=32.0),
            JointSpec("dst:left_lower_leg", "dst:left_upper_leg", length=31.0),
            JointSpec("dst:left_foot", "dst:left_lower_leg", length=9.0),
        ),
    )

    result = mapping.map_skeletons(source, target)

    assert result.ok is False
    assert "right_upper_leg" in result.missing_source_roles
    assert "right_foot" in result.missing_target_roles
    assert result.role_entries["left_upper_leg"][0].target_joint == "dst:left_upper_leg"
    assert result.role_entries["left_foot"][0].target_joint == "dst:left_foot"
    assert result.warnings[0].code == "ROLE_MAPPING_MISSING"


def test_reviewed_mapping_validation_groups_roles_and_accepts_manual_completion() -> None:
    source = _load_snapshot("complete_biped.json", "source")
    target = _load_snapshot("complete_biped.json", "target")
    automatic = mapping.map_skeletons(source, target)

    reviewed = mapping.validate_mapping_override(source, target, automatic.mapping)

    assert reviewed.ok is True
    assert reviewed.missing_source_roles == ()
    assert reviewed.missing_target_roles == ()
    assert reviewed.role_entries["left_foot"][0].target_joint == "target:left_foot"


def test_reviewed_mapping_validation_reports_missing_roles_and_duplicate_targets() -> None:
    source = _load_snapshot("complete_biped.json", "source")
    target = _load_snapshot("complete_biped.json", "target")
    automatic = mapping.map_skeletons(source, target)
    entries = list(automatic.mapping.entries)
    entries = [
        entry
        for entry in entries
        if entry.source_joint != "source:left_lower_leg"
    ]
    entries.append(
        MappingEntry(
            "source:left_lower_leg",
            "target:left_foot",
            confidence=1.0,
            manual=True,
        )
    )

    reviewed = mapping.validate_mapping_override(source, target, entries)

    assert reviewed.ok is False
    assert reviewed.duplicate_target_joints == ("target:left_foot",)
    assert reviewed.missing_target_roles == ("left_lower_leg",)


@pytest.mark.parametrize(
    ("name", "normalized", "auxiliary"),
    [
        ("source:left_upper_leg", "l_upper_leg", False),
        ("char:rightFoot_end", "r_foot_end", True),
        ("|source:Arm_L", "arm_l", False),
    ],
)
def test_name_normalization_and_auxiliary_detection(
    name: str,
    normalized: str,
    auxiliary: bool,
) -> None:
    assert mapping.normalize_joint_name(name) == normalized
    assert mapping.is_auxiliary_joint(name) is auxiliary
