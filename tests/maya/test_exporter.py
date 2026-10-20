"""Maya integration coverage for scoped FBX export and output protection."""

from pathlib import Path

import maya.cmds as cmds
import pytest

from retarget_pro.maya_adapter import exporter, file_io


def _make_animated_target() -> str:
    cmds.file(new=True, force=True)
    root = cmds.joint(name="target_root", position=(0.0, 0.0, 0.0))
    cmds.joint(name="target_spine", position=(0.0, 10.0, 0.0))
    cmds.select(clear=True)
    cmds.setKeyframe(root, attribute="translateX", time=1, value=0.0)
    cmds.setKeyframe(root, attribute="translateX", time=12, value=5.0)
    cmds.setKeyframe(root, attribute="rotateY", time=1, value=0.0)
    cmds.setKeyframe(root, attribute="rotateY", time=12, value=45.0)
    return root


def test_default_output_naming_allocates_incrementing_non_overwriting_paths(tmp_path: Path) -> None:
    first = exporter.default_output_path(tmp_path / "walk-cycle.fbx", tmp_path)
    first.touch()
    second = exporter.default_output_path(tmp_path / "walk-cycle.fbx", tmp_path)
    second.touch()
    third = exporter.default_output_path(tmp_path / "walk-cycle.fbx", tmp_path)

    assert first.name == "walk-cycle_retargeted.fbx"
    assert second.name == "walk-cycle_retargeted1.fbx"
    assert third.name == "walk-cycle_retargeted2.fbx"


def test_export_reimports_animated_joint_hierarchy_and_restores_selection(tmp_path: Path) -> None:
    root = _make_animated_target()
    other = cmds.joint(name="unrelated_joint", position=(20.0, 0.0, 0.0))
    cmds.select(other, replace=True)
    output = tmp_path / "walk-cycle_retargeted.fbx"

    result = exporter.export_fbx(root, output)

    assert Path(result.output_path) == output.resolve()
    assert output.is_file()
    assert cmds.ls(selection=True, long=True) == ["|unrelated_joint"]
    assert result.exported_nodes[0].endswith("|target_root")
    assert all("unrelated_joint" not in node for node in result.exported_nodes)

    imported = file_io.import_fbx(output)
    assert len(imported.root_joints) == 1
    imported_root = imported.root_joints[0]
    assert cmds.keyframe(imported_root, query=True, keyframeCount=True) >= 4
    assert cmds.listRelatives(imported_root, allDescendents=True, type="joint")


def test_existing_explicit_output_is_suffixed_without_overwrite(tmp_path: Path) -> None:
    root = _make_animated_target()
    output = tmp_path / "fixed.fbx"
    output.write_bytes(b"existing")

    result = exporter.export_fbx(root, output)

    assert Path(result.output_path).name == "fixed1.fbx"
    assert output.read_bytes() == b"existing"


def test_invalid_output_directory_is_blocking(tmp_path: Path) -> None:
    root = _make_animated_target()
    missing_directory = tmp_path / "missing"

    with pytest.raises(exporter.FbxExportError) as error:
        exporter.export_fbx(root, tmp_path / "missing" / "output.fbx")

    assert error.value.diagnostic.code == "FBX_OUTPUT_DIRECTORY_INVALID"
    assert not missing_directory.exists()

