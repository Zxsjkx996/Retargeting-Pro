"""Maya integration coverage for FBX import and namespace isolation."""

from pathlib import Path

import maya.cmds as cmds
import pytest

from retarget_pro.maya_adapter import file_io


def _create_fbx(path: Path, root_name: str = "source_root") -> None:
    """Create a minimal temporary FBX using Maya's own exporter."""
    if not cmds.pluginInfo("fbxmaya", query=True, loaded=True):
        cmds.loadPlugin("fbxmaya", quiet=True)
    cmds.file(new=True, force=True)
    root = cmds.joint(name=root_name, position=(0.0, 0.0, 0.0))
    cmds.joint(name="{}_child".format(root_name), position=(0.0, 10.0, 0.0))
    cmds.select(root, replace=True)
    cmds.file(
        str(path),
        force=True,
        options="v=0;",
        type="FBX export",
        exportSelected=True,
    )
    cmds.file(new=True, force=True)


def test_namespace_sanitization_is_deterministic() -> None:
    assert file_io.sanitize_namespace("My Char-01.fbx") == "My_Char_01"
    assert file_io.sanitize_namespace("123.fbx") == "_123"
    assert file_io.sanitize_namespace("...fbx") == "imported"


def test_two_imports_allocate_distinct_namespaces_and_report_roots(tmp_path: Path) -> None:
    source_path = tmp_path / "walk-cycle.fbx"
    _create_fbx(source_path)

    first = file_io.import_fbx(source_path)
    second = file_io.import_fbx(source_path)

    assert first.namespace == "walk_cycle"
    assert second.namespace == "walk_cycle1"
    assert first.namespace != second.namespace
    assert cmds.namespace(exists=first.namespace)
    assert cmds.namespace(exists=second.namespace)
    assert len(first.root_joints) == 1
    assert len(second.root_joints) == 1
    assert first.root_joints[0].endswith("|walk_cycle:source_root")
    assert second.root_joints[0].endswith("|walk_cycle1:source_root")
    assert set(first.imported_nodes).isdisjoint(second.imported_nodes)


def test_import_restores_callers_namespace(tmp_path: Path) -> None:
    source_path = tmp_path / "namespace-test.fbx"
    _create_fbx(source_path)
    cmds.namespace(add="caller_space")
    cmds.namespace(setNamespace="caller_space")

    try:
        result = file_io.import_fbx(source_path)
        assert result.namespace == "namespace_test"
        assert cmds.namespaceInfo(currentNamespace=True) == "caller_space"
    finally:
        cmds.namespace(setNamespace=":")
        if cmds.namespace(exists="caller_space"):
            cmds.namespace(removeNamespace="caller_space", mergeNamespaceWithRoot=True)


def test_invalid_or_corrupt_fbx_does_not_leave_namespace(tmp_path: Path) -> None:
    missing_path = tmp_path / "missing-file.fbx"
    with pytest.raises(file_io.FbxImportError) as missing_error:
        file_io.import_fbx(missing_path)
    assert missing_error.value.diagnostic.code == "FBX_FILE_NOT_FOUND"
    assert not cmds.namespace(exists="missing_file")

    corrupt_path = tmp_path / "corrupt-file.fbx"
    corrupt_path.write_text("not an FBX file", encoding="ascii")
    with pytest.raises(file_io.FbxImportError) as corrupt_error:
        file_io.import_fbx(corrupt_path)
    assert corrupt_error.value.diagnostic.code == "FBX_IMPORT_FAILED"
    assert not cmds.namespace(exists="corrupt_file")

    unsupported_path = tmp_path / "unsupported.txt"
    unsupported_path.write_text("not an FBX file", encoding="ascii")
    with pytest.raises(file_io.FbxImportError) as unsupported_error:
        file_io.import_fbx(unsupported_path)
    assert unsupported_error.value.diagnostic.code == "UNSUPPORTED_FILE_TYPE"
