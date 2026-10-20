import inspect
import json
from pathlib import Path

import pytest

from retarget_pro.core import template
from retarget_pro.core.types import (
    JointSpec,
    MappingEntry,
    MappingSet,
    OffsetSettings,
    SkeletonSnapshot,
)


def _snapshot(namespace: str, extra_joint: bool = False, root_name: str = "hips") -> SkeletonSnapshot:
    root = "{}:{}".format(namespace, root_name)
    joints = [
        JointSpec(root, None),
        JointSpec("{}:spine".format(namespace), root, length=10.0),
        JointSpec("{}:left_upper_leg".format(namespace), root, length=40.0),
    ]
    if extra_joint:
        joints.append(
            JointSpec(
                "{}:left_leg_twist".format(namespace),
                "{}:left_upper_leg".format(namespace),
                length=18.0,
            )
        )
    return SkeletonSnapshot(root, tuple(joints))


def _document(snapshot: SkeletonSnapshot) -> template.TemplateDocument:
    mapping = MappingSet(
        entries=(
            MappingEntry(
                "source:hips",
                "target:hips",
                confidence=0.98,
                manual=True,
                reason="confirmed",
            ),
        )
    )
    offsets = OffsetSettings(
        knee_twist={"left": 0.1},
        shoulder_offset=(0.1, 0.2, 0.3),
    )
    return template.create_template(snapshot, mapping, offsets)


def test_template_is_an_importable_maya_independent_scaffold() -> None:
    assert template.__name__ == "retarget_pro.core.template"
    assert "import maya" not in inspect.getsource(template)


def test_fingerprint_is_exact_across_namespace_changes() -> None:
    source = _snapshot("source")
    renamed_namespace = _snapshot("character_v2")
    source_signature = template.skeleton_fingerprint(source)
    target_signature = template.skeleton_fingerprint(renamed_namespace)

    assert source_signature.digest == target_signature.digest
    match = template.compare_signature(target_signature, source_signature)
    assert match.decision == "exact"
    assert match.can_auto_apply is True


def test_extra_auxiliary_bone_requires_confirmation_and_root_change_rejects() -> None:
    base = _document(_snapshot("source"))
    extra = template.match_template(_snapshot("target", extra_joint=True), base)
    changed_root = template.match_template(_snapshot("target", root_name="pelvis"), base)

    assert extra.decision == "similar"
    assert extra.can_auto_apply is False
    assert any(item.startswith("added:left_leg_twist") for item in extra.differences)
    assert changed_root.decision == "rejected"
    assert changed_root.differences == ("root_name_changed",)


def test_template_round_trip_strips_namespaces_and_preserves_offsets(tmp_path: Path) -> None:
    document = _document(_snapshot("source"))
    path = tmp_path / "templates" / "humanoid.json"

    template.save_template(path, document)
    loaded = template.load_template(path)

    assert loaded.to_dict() == document.to_dict()
    assert loaded.mapping.entries[0].source_joint == "hips"
    assert loaded.mapping.entries[0].target_joint == "hips"
    assert loaded.mapping.entries[0].manual is True
    assert loaded.offsets.knee_twist == {"left": 0.1}
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 2


def test_write_failure_leaves_in_memory_mapping_unchanged(tmp_path: Path) -> None:
    original_mapping = MappingSet(
        entries=(MappingEntry("source:hips", "target:hips", 1.0, manual=True),)
    )
    document = template.create_template(_snapshot("source"), original_mapping)

    with pytest.raises(template.TemplateError) as error:
        template.save_template(tmp_path, document)

    assert error.value.diagnostic.code == "TEMPLATE_WRITE_FAILED"
    assert original_mapping.entries[0].source_joint == "source:hips"
    assert document.mapping.entries[0].source_joint == "hips"


def test_unsupported_version_and_tampered_signature_are_rejected(tmp_path: Path) -> None:
    document = _document(_snapshot("source"))
    payload = document.to_dict()
    payload["version"] = 3
    unsupported_path = tmp_path / "unsupported.json"
    unsupported_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(template.TemplateError) as unsupported_error:
        template.load_template(unsupported_path)
    assert unsupported_error.value.diagnostic.code == "UNSUPPORTED_TEMPLATE_VERSION"

    payload = document.to_dict()
    payload["skeleton_signature"]["root_name"] = "changed"
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(template.TemplateError) as tampered_error:
        template.load_template(tampered_path)
    assert tampered_error.value.diagnostic.code == "TEMPLATE_SIGNATURE_INVALID"


def test_v1_template_migrates_without_modifying_source(tmp_path: Path) -> None:
    document = _document(_snapshot("source"))
    payload = document.to_dict()
    payload["version"] = 1
    payload["skeleton_signature"]["version"] = 1
    payload["skeleton_signature"]["digest"] = template._signature_digest(
        1,
        payload["skeleton_signature"]["root_name"],
        tuple(
            (item["name"], item["parent"])
            for item in payload["skeleton_signature"]["joints"]
        ),
    )
    source = tmp_path / "legacy.json"
    original = json.dumps(payload, indent=2)
    source.write_text(original, encoding="utf-8")

    loaded = template.load_template(source)

    assert loaded.version == 2
    assert loaded.to_dict()["skeleton_signature"]["version"] == 2
    assert source.read_text(encoding="utf-8") == original

    migrated_path = tmp_path / "migrated.json"
    assert template.migrate_template_file(source, migrated_path) == migrated_path
    assert json.loads(migrated_path.read_text(encoding="utf-8"))["version"] == 2


def test_failed_migration_preserves_legacy_source(tmp_path: Path) -> None:
    source = tmp_path / "broken_legacy.json"
    payload = {"version": 1, "skeleton_signature": {"version": 1}}
    original = json.dumps(payload)
    source.write_text(original, encoding="utf-8")

    with pytest.raises(template.TemplateError) as error:
        template.migrate_template_file(source)

    assert error.value.diagnostic.code == "TEMPLATE_MIGRATION_FAILED"
    assert source.read_text(encoding="utf-8") == original


def test_repository_prefers_project_template_and_falls_back_to_user(tmp_path: Path) -> None:
    user = tmp_path / "maya_user"
    project = tmp_path / "project"
    user.mkdir()
    project.mkdir()
    user_template = _document(_snapshot("user"))
    project_template = _document(_snapshot("project"))
    template.save_template(user / "humanoid.json", user_template)
    template.save_template(project / "humanoid.json", project_template)
    repository = template.TemplateRepository(user, project)

    assert repository.find("humanoid.json") == project / "humanoid.json"
    assert repository.load("humanoid.json").skeleton_signature.root_name == "hips"
    assert (user / "humanoid.json").is_file()

    (project / "humanoid.json").unlink()
    assert repository.find("humanoid.json") == user / "humanoid.json"


def test_repository_rejects_path_traversal_and_reports_search_roots(tmp_path: Path) -> None:
    repository = template.TemplateRepository(tmp_path / "user", tmp_path / "project")

    with pytest.raises(ValueError, match="relative file name"):
        repository.find("../humanoid.json")
    with pytest.raises(template.TemplateError) as error:
        repository.find("missing.json")

    assert error.value.diagnostic.code == "TEMPLATE_FILE_NOT_FOUND"
    assert error.value.diagnostic.details["searched"] == [
        str(tmp_path / "project" / "missing.json"),
        str(tmp_path / "user" / "missing.json"),
    ]
