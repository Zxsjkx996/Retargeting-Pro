"""Maya-side FBX export for one target joint hierarchy and its animation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import maya.cmds as cmds
import maya.mel as mel

from retarget_pro.core.types import Diagnostic


class FbxExportError(RuntimeError):
    """Raised when an FBX export cannot complete without losing scene selection state."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class FbxExportResult:
    """Pure summary of one successful FBX export."""

    output_path: str
    root_joint: str
    exported_nodes: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible export summary."""
        return {
            "output_path": self.output_path,
            "root_joint": self.root_joint,
            "exported_nodes": list(self.exported_nodes),
        }


def _error(
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> FbxExportError:
    return FbxExportError(Diagnostic.blocking(code, message, details or {}))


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


def default_output_path(input_path: str | Path, output_directory: str | Path) -> Path:
    """Return the first unused DEC-12 path for an input FBX and output directory."""
    source = Path(input_path).expanduser()
    directory = Path(output_directory).expanduser()
    if source.suffix.lower() != ".fbx":
        raise _error(
            "UNSUPPORTED_FILE_TYPE",
            "The input path used for FBX naming must end with .fbx.",
            {"path": str(source)},
        )
    if not directory.is_dir():
        raise _error(
            "FBX_OUTPUT_DIRECTORY_INVALID",
            "FBX output directory does not exist.",
            {"directory": str(directory)},
        )
    base = directory / (source.stem + "_retargeted.fbx")
    return _allocate_path(base)


def _allocate_path(path: Path) -> Path:
    """Return a non-existing path, adding a numeric suffix before the extension."""
    candidate = path
    suffix = 1
    while candidate.exists():
        candidate = path.with_name("{}{}.fbx".format(path.stem, suffix))
        suffix += 1
    return candidate


def _resolve_output_path(
    output_path: str | Path | None,
    input_path: str | Path | None,
    output_directory: str | Path | None,
) -> Path:
    if output_path is None:
        if input_path is None or output_directory is None:
            raise _error(
                "FBX_OUTPUT_PATH_REQUIRED",
                "Provide output_path or both input_path and output_directory.",
            )
        return default_output_path(input_path, output_directory)
    path = Path(output_path).expanduser()
    if path.suffix.lower() != ".fbx":
        raise _error(
            "UNSUPPORTED_FILE_TYPE",
            "FBX output path must end with .fbx.",
            {"path": str(path)},
        )
    if not path.parent.is_dir():
        raise _error(
            "FBX_OUTPUT_DIRECTORY_INVALID",
            "FBX output directory does not exist.",
            {"directory": str(path.parent)},
        )
    if not os.access(str(path.parent), os.W_OK):
        raise _error(
            "FBX_OUTPUT_NOT_WRITABLE",
            "FBX output directory is not writable.",
            {"directory": str(path.parent)},
        )
    return _allocate_path(path)


def _resolve_joint(root_joint: str) -> str:
    matches = cmds.ls(root_joint, type="joint", long=True) or []
    if len(matches) != 1:
        code = "JOINT_NOT_FOUND" if not matches else "AMBIGUOUS_JOINT_NAME"
        raise _error(
            code,
            "Export root must resolve to exactly one Maya joint.",
            {"root_joint": root_joint, "matches": sorted(matches)},
        )
    return matches[0]


def _joint_hierarchy(root_joint: str) -> tuple[str, ...]:
    descendants = cmds.listRelatives(
        root_joint,
        allDescendents=True,
        type="joint",
        fullPath=True,
    ) or []
    return (root_joint, *tuple(reversed(descendants)))


def _restore_selection(selection: Sequence[str]) -> None:
    existing = [node for node in selection if cmds.objExists(node)]
    cmds.select(existing, replace=True) if existing else cmds.select(clear=True)


def _export_selected(path: Path) -> None:
    """Export the current selection through Maya's translator or FBX MEL fallback."""
    try:
        cmds.file(
            str(path),
            force=False,
            options="v=0;",
            type="FBX export",
            exportSelected=True,
        )
        return
    except Exception as first_error:
        normalized_path = str(path).replace("\\", "/").replace('"', '\\"')
        try:
            mel.eval('FBXExport -f "{}" -s'.format(normalized_path))
            return
        except Exception as fallback_error:
            raise RuntimeError(
                "FBX translator export failed: {}; MEL fallback failed: {}".format(
                    first_error, fallback_error
                )
            ) from fallback_error


def export_fbx(
    root_joint: str,
    output_path: str | Path | None = None,
    *,
    input_path: str | Path | None = None,
    output_directory: str | Path | None = None,
) -> FbxExportResult:
    """Export one joint hierarchy and related animation while restoring Maya selection."""
    root = _resolve_joint(root_joint)
    path = _resolve_output_path(output_path, input_path, output_directory)
    _ensure_fbx_plugin()
    original_selection = tuple(cmds.ls(selection=True, long=True) or [])
    hierarchy = _joint_hierarchy(root)
    try:
        cmds.select(list(hierarchy), replace=True)
        _export_selected(path)
        if not path.is_file():
            raise RuntimeError("Maya FBX export returned without creating the output file")
    except FbxExportError:
        raise
    except Exception as exc:
        raise _error(
            "FBX_EXPORT_FAILED",
            "FBX export failed; no success result was produced.",
            {"path": str(path), "reason": str(exc)},
        ) from exc
    finally:
        try:
            _restore_selection(original_selection)
        except Exception as exc:
            if path.is_file():
                raise _error(
                    "FBX_SELECTION_RESTORE_FAILED",
                    "FBX export completed but Maya selection could not be restored.",
                    {"path": str(path), "reason": str(exc)},
                ) from exc
            raise
    return FbxExportResult(
        output_path=str(path.resolve()),
        root_joint=root,
        exported_nodes=hierarchy,
    )
