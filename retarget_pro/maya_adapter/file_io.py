"""Maya FBX import helpers with deterministic namespace isolation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import maya.cmds as cmds
import maya.mel as mel

from retarget_pro.core.types import Diagnostic


_FBX_SUFFIX = ".fbx"
_NAMESPACE_INVALID_CHARS = re.compile(r"[^A-Za-z0-9_]+")
_NAMESPACE_PREFIX = re.compile(r"^[A-Za-z_]")


class FbxImportError(RuntimeError):
    """Raised when an FBX cannot be imported without violating scene isolation."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class FbxImportResult:
    """Pure summary of one successful FBX import."""

    source_path: str
    namespace: str
    imported_nodes: tuple[str, ...]
    root_joints: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible import summary."""
        return {
            "source_path": self.source_path,
            "namespace": self.namespace,
            "imported_nodes": list(self.imported_nodes),
            "root_joints": list(self.root_joints),
        }


def _error(
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> FbxImportError:
    return FbxImportError(Diagnostic.blocking(code, message, details or {}))


def sanitize_namespace(file_path: str | Path) -> str:
    """Convert an FBX filename stem into a valid, non-empty Maya namespace."""
    stem = Path(file_path).stem
    sanitized = _NAMESPACE_INVALID_CHARS.sub("_", stem).strip("_")
    if not sanitized:
        sanitized = "imported"
    if not _NAMESPACE_PREFIX.match(sanitized):
        sanitized = "_" + sanitized
    return sanitized


def allocate_namespace(file_path: str | Path) -> str:
    """Return the first unused namespace derived from an FBX filename."""
    base = sanitize_namespace(file_path)
    original_namespace = cmds.namespaceInfo(currentNamespace=True)
    try:
        cmds.namespace(setNamespace=":")
        candidate = base
        suffix = 1
        while cmds.namespace(exists=candidate):
            candidate = "{}{}".format(base, suffix)
            suffix += 1
        return candidate
    finally:
        cmds.namespace(setNamespace=original_namespace)


def _validate_fbx_path(file_path: str | Path) -> Path:
    path = Path(file_path).expanduser()
    if not path.is_file():
        raise _error(
            "FBX_FILE_NOT_FOUND",
            "FBX file does not exist.",
            {"path": str(path)},
        )
    if path.suffix.lower() != _FBX_SUFFIX:
        raise _error(
            "UNSUPPORTED_FILE_TYPE",
            "Only .fbx files can be imported by the V1 FBX adapter.",
            {"path": str(path), "suffix": path.suffix},
        )
    return path.resolve()


def _ensure_fbx_plugin() -> None:
    try:
        loaded = bool(cmds.pluginInfo("fbxmaya", query=True, loaded=True))
        if not loaded:
            cmds.loadPlugin("fbxmaya", quiet=True)
        if not cmds.pluginInfo("fbxmaya", query=True, loaded=True):
            raise RuntimeError("fbxmaya did not report loaded after loadPlugin")
    except Exception as exc:
        raise _error(
            "FBX_PLUGIN_UNAVAILABLE",
            "Maya FBX plugin could not be loaded.",
            {"reason": str(exc)},
        ) from exc


def _disable_fbx_import_ui() -> None:
    """Keep FBX imports non-interactive so batch tasks cannot be blocked by a modal dialog."""
    try:
        mel.eval("FBXImportShowUI -v false;")
    except Exception as exc:
        raise _error(
            "FBX_IMPORT_UI_CONFIG_FAILED",
            "Maya could not disable the FBX import dialog for a non-interactive import.",
            {"reason": str(exc)},
        ) from exc


def _full_node_names(nodes: Sequence[str] | None) -> tuple[str, ...]:
    if not nodes:
        return ()
    return tuple(sorted(cmds.ls(list(nodes), long=True) or nodes))


def _namespace_nodes(namespace: str) -> tuple[str, ...]:
    direct = cmds.ls("{}:*".format(namespace), long=True) or []
    if direct:
        return tuple(sorted(direct))
    prefix = "|{}:".format(namespace)
    nested = [
        node
        for node in (cmds.ls("*", long=True) or [])
        if str(node).startswith(prefix)
    ]
    return tuple(sorted(nested))


def _import_with_fbx_command(path: Path) -> tuple[str, ...]:
    """Import through the FBX command API without opening the FBX options window."""
    before = set(cmds.ls(long=True) or [])
    normalized_path = str(path).replace("\\", "/").replace('"', '\\"')
    try:
        mel.eval("FBXImportMode -v add;")
        mel.eval('FBXImport -f "{}";'.format(normalized_path))
    except Exception as exc:
        raise _error(
            "FBX_IMPORT_FAILED",
            "FBX command import failed; the allocated namespace will be removed.",
            {"path": str(path), "reason": str(exc)},
        ) from exc
    after = set(cmds.ls(long=True) or [])
    return tuple(sorted(after - before))


def _delete_import_artifacts(namespace: str, nodes: Sequence[str]) -> None:
    """Delete nodes from a newly allocated namespace before removing that namespace."""
    current_namespace = cmds.namespaceInfo(currentNamespace=True)
    try:
        cmds.namespace(setNamespace=":")
        imported = tuple(nodes) or _namespace_nodes(namespace)
        if imported:
            cmds.delete(list(imported))
        if cmds.namespace(exists=namespace):
            cmds.namespace(removeNamespace=namespace, mergeNamespaceWithRoot=True)
    finally:
        if current_namespace != namespace and cmds.namespace(exists=current_namespace):
            cmds.namespace(setNamespace=current_namespace)
        else:
            cmds.namespace(setNamespace=":")


def _create_namespace_guard(namespace: str) -> str | None:
    if namespace == ":":
        return None
    try:
        return cmds.createNode("network", name="__retarget_pro_namespace_guard")
    except Exception as exc:
        raise _error(
            "NAMESPACE_GUARD_FAILED",
            "The caller namespace could not be protected during FBX import.",
            {"namespace": namespace, "reason": str(exc)},
        ) from exc


def _restore_namespace(namespace: str, guard_node: str | None) -> None:
    cmds.namespace(setNamespace=":")
    if guard_node and cmds.objExists(guard_node):
        cmds.delete(guard_node)
    if namespace != ":" and cmds.namespace(exists=namespace):
        cmds.namespace(setNamespace=namespace)


def _root_joints(namespace: str) -> tuple[str, ...]:
    prefix = "|{}:".format(namespace)
    joints = [
        joint
        for joint in (cmds.ls(type="joint", long=True) or [])
        if str(joint).startswith(prefix)
    ]
    roots: list[str] = []
    imported_set = set(joints)
    for joint in joints:
        parent_joints = cmds.listRelatives(joint, parent=True, type="joint", fullPath=True) or []
        if not parent_joints or parent_joints[0] not in imported_set:
            roots.append(joint)
    return tuple(sorted(roots))


def import_fbx(file_path: str | Path) -> FbxImportResult:
    """Import one FBX under a fresh namespace and return its imported node summary."""
    path = _validate_fbx_path(file_path)
    _ensure_fbx_plugin()
    _disable_fbx_import_ui()
    original_namespace = cmds.namespaceInfo(currentNamespace=True)
    guard_node = _create_namespace_guard(original_namespace)
    namespace = allocate_namespace(path)
    imported_nodes: tuple[str, ...] = ()
    try:
        cmds.namespace(setNamespace=":")
        cmds.namespace(add=namespace)
        # FBX's importer uses Maya's current namespace; its file ``namespace`` flag
        # is not honored consistently across Maya versions.
        cmds.namespace(setNamespace=namespace)
        imported_nodes = _import_with_fbx_command(path)
        if not imported_nodes:
            imported_nodes = _namespace_nodes(namespace)
        if not imported_nodes:
            raise RuntimeError("FBX import returned no nodes")
    except FbxImportError:
        try:
            _delete_import_artifacts(namespace, imported_nodes)
        finally:
            _restore_namespace(original_namespace, guard_node)
        raise
    except Exception as exc:
        cleanup_error: Exception | None = None
        try:
            _delete_import_artifacts(namespace, imported_nodes)
        except Exception as cleanup_exc:  # pragma: no cover - depends on Maya failure mode
            cleanup_error = cleanup_exc
        finally:
            _restore_namespace(original_namespace, guard_node)
        details: dict[str, object] = {
            "path": str(path),
            "namespace": namespace,
            "reason": str(exc),
        }
        if cleanup_error is not None:
            details["cleanup_reason"] = str(cleanup_error)
            raise _error(
                "FBX_IMPORT_CLEANUP_FAILED",
                "FBX import failed and its temporary namespace could not be cleaned up.",
                details,
            ) from exc
        raise _error(
            "FBX_IMPORT_FAILED",
            "FBX import failed; the allocated namespace was removed.",
            details,
        ) from exc
    else:
        _restore_namespace(original_namespace, guard_node)

    return FbxImportResult(
        source_path=str(path),
        namespace=namespace,
        imported_nodes=imported_nodes,
        root_joints=_root_joints(namespace),
    )
