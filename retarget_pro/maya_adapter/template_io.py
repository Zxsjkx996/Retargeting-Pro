"""Maya adapter for saving and applying namespace-independent retarget templates."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

import maya.cmds as cmds

from retarget_pro.core import template
from retarget_pro.core.types import Diagnostic, MappingEntry, MappingSet, OffsetSettings
from retarget_pro.maya_adapter import scene_reader


class TemplateAdapterError(RuntimeError):
    """Raised when a template cannot be saved or applied to the current Maya scene."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(code: str, message: str, details: dict[str, object] | None = None) -> TemplateAdapterError:
    return TemplateAdapterError(Diagnostic.blocking(code, message, details or {}))


def _validate_name(name: str) -> str:
    candidate = Path(name.strip())
    if not name.strip() or candidate.is_absolute() or len(candidate.parts) != 1:
        raise _error("INVALID_TEMPLATE_NAME", "Template name must be a file name only.")
    if candidate.suffix.lower() != ".json":
        candidate = candidate.with_suffix(".json")
    return candidate.name


def _repository() -> template.TemplateRepository:
    user_directory = Path(str(cmds.internalVar(userAppDir=True))) / "retarget_pro" / "templates"
    project_root = Path(str(cmds.workspace(query=True, rootDirectory=True) or "."))
    project_directory = project_root / "retarget_pro" / "templates"
    return template.TemplateRepository(user_directory, project_directory)


def _joint_by_leaf(snapshot: scene_reader.SkeletonSnapshot) -> dict[str, tuple[str, ...]]:
    result: dict[str, list[str]] = {}
    for joint in snapshot.joints:
        leaf = template.strip_namespace(joint.name)
        result.setdefault(leaf, []).append(joint.name)
    return {key: tuple(values) for key, values in result.items()}


def _resolve_mapping(
    document: template.TemplateDocument,
    source_snapshot: scene_reader.SkeletonSnapshot,
    target_snapshot: scene_reader.SkeletonSnapshot,
) -> MappingSet:
    source_by_leaf = _joint_by_leaf(source_snapshot)
    target_by_leaf = _joint_by_leaf(target_snapshot)
    entries: list[MappingEntry] = []
    for entry in document.mapping.entries:
        source_matches = source_by_leaf.get(entry.source_joint, ())
        target_matches = target_by_leaf.get(entry.target_joint, ())
        if len(source_matches) != 1 or len(target_matches) != 1:
            raise _error(
                "TEMPLATE_MAPPING_JOINT_MISSING",
                "Template mapping could not resolve a unique scene joint.",
                {
                    "source_joint": entry.source_joint,
                    "target_joint": entry.target_joint,
                    "source_matches": list(source_matches),
                    "target_matches": list(target_matches),
                },
            )
        entries.append(
            MappingEntry(
                source_matches[0],
                target_matches[0],
                entry.confidence,
                manual=True,
                reason="loaded from template",
            )
        )
    return MappingSet(tuple(entries))


@dataclass(frozen=True)
class TemplateApplication:
    """Loaded template, match decision, resolved mapping, and source path."""

    path: Path
    document: template.TemplateDocument
    match: template.TemplateMatch
    mapping: MappingSet


def save_mapping_template(
    source_root: str,
    target_root: str,
    mapping: MappingSet,
    name: str,
    offsets: OffsetSettings | None = None,
) -> Path:
    """Save a target-skeleton template into the project template directory."""
    target_snapshot = scene_reader.read_skeleton(target_root)
    document = template.create_template(target_snapshot, mapping, offsets)
    destination = _repository().project_directory
    if destination is None:  # pragma: no cover - repository always has a project root
        raise _error("TEMPLATE_DIRECTORY_INVALID", "Project template directory is unavailable.")
    path = destination / _validate_name(name)
    try:
        template.save_template(path, document)
    except template.TemplateError as exc:
        raise TemplateAdapterError(exc.diagnostic) from exc
    return path


def load_mapping_template(
    source_root: str,
    target_root: str,
    name: str,
) -> TemplateApplication:
    """Load, match, and resolve a project-first template for the selected skeletons."""
    source_snapshot = scene_reader.read_skeleton(source_root)
    target_snapshot = scene_reader.read_skeleton(target_root)
    repository = _repository()
    try:
        path = repository.find(_validate_name(name))
        document = template.load_template(path)
    except template.TemplateError as exc:
        raise TemplateAdapterError(exc.diagnostic) from exc
    match = template.match_template(target_snapshot, document)
    if match.decision == "rejected":
        raise _error(
            "TEMPLATE_MATCH_REJECTED",
            "Template does not match the selected target skeleton.",
            match.to_dict(),
        )
    try:
        mapping = _resolve_mapping(document, source_snapshot, target_snapshot)
    except TemplateAdapterError:
        raise
    return TemplateApplication(path, document, match, mapping)
