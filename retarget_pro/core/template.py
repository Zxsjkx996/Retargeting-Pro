"""Namespace-independent skeleton fingerprints and versioned JSON templates."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .types import Diagnostic, MappingEntry, MappingSet, OffsetSettings, SkeletonSnapshot


TEMPLATE_VERSION = 2
PREVIOUS_TEMPLATE_VERSION = 1


class TemplateError(ValueError):
    """Raised when a template cannot be read, written, or validated."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> TemplateError:
    return TemplateError(Diagnostic.blocking(code, message, details or {}))


def strip_namespace(name: str) -> str:
    """Return a Maya DAG leaf name without namespace components."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be a non-empty string")
    return name.rsplit("|", 1)[-1].rsplit(":", 1)[-1]


@dataclass(frozen=True)
class SkeletonSignature:
    """Stable root, hierarchy, and naming summary used for template matching."""

    version: int
    root_name: str
    joints: tuple[tuple[str, str | None], ...]
    digest: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible signature."""
        return {
            "version": self.version,
            "root_name": self.root_name,
            "joints": [
                {"name": name, "parent": parent}
                for name, parent in self.joints
            ],
            "digest": self.digest,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "SkeletonSignature":
        """Validate and construct a signature from JSON data."""
        try:
            version = int(payload["version"])
            root_name = str(payload["root_name"])
            joints = tuple(
                (str(item["name"]), item.get("parent"))
                for item in payload["joints"]
            )
            digest = str(payload["digest"])
        except (KeyError, TypeError, ValueError) as exc:
            raise _error(
                "TEMPLATE_SCHEMA_INVALID",
                "Template skeleton signature has invalid fields.",
                {"reason": str(exc)},
            ) from exc
        expected = _signature_digest(version, root_name, joints)
        if digest != expected:
            raise _error(
                "TEMPLATE_SIGNATURE_INVALID",
                "Template skeleton signature digest does not match its contents.",
                {"expected": expected, "actual": digest},
            )
        return cls(version, root_name, joints, digest)


@dataclass(frozen=True)
class TemplateMatch:
    """Result of comparing a current skeleton against a template signature."""

    decision: str
    score: float
    differences: tuple[str, ...]
    can_auto_apply: bool

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible match decision."""
        return {
            "decision": self.decision,
            "score": self.score,
            "differences": list(self.differences),
            "can_auto_apply": self.can_auto_apply,
        }


@dataclass(frozen=True)
class TemplateDocument:
    """Versioned mapping and offsets payload associated with a skeleton signature."""

    version: int
    skeleton_signature: SkeletonSignature
    mapping: MappingSet
    offsets: OffsetSettings

    def __post_init__(self) -> None:
        if self.version != TEMPLATE_VERSION:
            raise ValueError("unsupported template version")

    def to_dict(self) -> dict[str, Any]:
        """Return the complete JSON-compatible template document."""
        return {
            "version": self.version,
            "skeleton_signature": self.skeleton_signature.to_dict(),
            "mapping": self.mapping.to_dict(),
            "offsets": self.offsets.to_dict(),
        }


def _signature_digest(
    version: int,
    root_name: str,
    joints: tuple[tuple[str, str | None], ...],
) -> str:
    canonical = json.dumps(
        {
            "version": version,
            "root_name": root_name,
            "joints": [{"name": name, "parent": parent} for name, parent in joints],
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def skeleton_fingerprint(snapshot: SkeletonSnapshot) -> SkeletonSignature:
    """Build a deterministic signature with all namespace components removed."""
    if not isinstance(snapshot, SkeletonSnapshot):
        raise TypeError("snapshot must be a SkeletonSnapshot")
    joints = tuple(
        sorted(
            (
                strip_namespace(joint.name),
                strip_namespace(joint.parent) if joint.parent else None,
            )
            for joint in snapshot.joints
        )
    )
    root_name = strip_namespace(snapshot.root_name)
    digest = _signature_digest(TEMPLATE_VERSION, root_name, joints)
    return SkeletonSignature(TEMPLATE_VERSION, root_name, joints, digest)


def _strip_mapping_namespaces(mapping: MappingSet) -> MappingSet:
    return MappingSet(
        entries=tuple(
            MappingEntry(
                source_joint=strip_namespace(entry.source_joint),
                target_joint=strip_namespace(entry.target_joint),
                confidence=entry.confidence,
                manual=entry.manual,
                reason=entry.reason,
            )
            for entry in mapping.entries
        )
    )


def create_template(
    snapshot: SkeletonSnapshot,
    mapping: MappingSet,
    offsets: OffsetSettings | None = None,
) -> TemplateDocument:
    """Create a current-version template, removing namespaces from mapping names."""
    if not isinstance(mapping, MappingSet):
        raise TypeError("mapping must be a MappingSet")
    return TemplateDocument(
        version=TEMPLATE_VERSION,
        skeleton_signature=skeleton_fingerprint(snapshot),
        mapping=_strip_mapping_namespaces(mapping),
        offsets=offsets or OffsetSettings(),
    )


def compare_signature(
    current: SkeletonSignature,
    template: SkeletonSignature,
) -> TemplateMatch:
    """Return exact, similar-confirmation, or rejected matching guidance."""
    if current.root_name != template.root_name:
        return TemplateMatch(
            "rejected",
            0.0,
            ("root_name_changed",),
            False,
        )
    if current.digest == template.digest:
        return TemplateMatch("exact", 1.0, (), True)

    current_map = dict(current.joints)
    template_map = dict(template.joints)
    current_names = set(current_map)
    template_names = set(template_map)
    added = sorted(current_names - template_names)
    removed = sorted(template_names - current_names)
    parent_changes = sorted(
        name
        for name in current_names & template_names
        if current_map[name] != template_map[name]
    )
    common = len(current_names & template_names)
    total = max(len(current_names), len(template_names), 1)
    score = round(common / total, 4)
    differences = tuple(
        ["added:" + ",".join(added)] if added else []
    ) + tuple(
        ["removed:" + ",".join(removed)] if removed else []
    ) + tuple(
        ["parent_changed:" + ",".join(parent_changes)] if parent_changes else []
    )
    if score >= 0.6 and not parent_changes:
        return TemplateMatch("similar", score, differences, False)
    return TemplateMatch("rejected", score, differences, False)


def match_template(snapshot: SkeletonSnapshot, document: TemplateDocument) -> TemplateMatch:
    """Compare a current snapshot against a version-one template document."""
    if not isinstance(document, TemplateDocument):
        raise TypeError("document must be a TemplateDocument")
    return compare_signature(skeleton_fingerprint(snapshot), document.skeleton_signature)


def _mapping_from_dict(payload: dict[str, Any]) -> MappingSet:
    try:
        entries = tuple(
            MappingEntry(
                source_joint=item["source_joint"],
                target_joint=item["target_joint"],
                confidence=item["confidence"],
                manual=item.get("manual", False),
                reason=item.get("reason", ""),
            )
            for item in payload["entries"]
        )
        return MappingSet(entries=entries)
    except (KeyError, TypeError, ValueError) as exc:
        raise _error(
            "TEMPLATE_SCHEMA_INVALID",
            "Template mapping has invalid fields.",
            {"reason": str(exc)},
        ) from exc


def _offsets_from_dict(payload: dict[str, Any]) -> OffsetSettings:
    try:
        return OffsetSettings(
            version=payload["version"],
            knee_twist=payload.get("knee_twist", {}),
            elbow_twist=payload.get("elbow_twist", {}),
            shoulder_offset=tuple(payload.get("shoulder_offset", (0.0, 0.0, 0.0))),
            hip_offset=tuple(payload.get("hip_offset", (0.0, 0.0, 0.0))),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise _error(
            "TEMPLATE_SCHEMA_INVALID",
            "Template offsets have invalid fields.",
            {"reason": str(exc)},
        ) from exc


def _copy_json_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Copy a JSON object without retaining references to caller-owned values."""
    try:
        copied = json.loads(json.dumps(dict(payload), allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise _error(
            "TEMPLATE_MIGRATION_FAILED",
            "Template could not be copied for migration.",
            {"reason": str(exc)},
        ) from exc
    if not isinstance(copied, dict):
        raise _error(
            "TEMPLATE_MIGRATION_FAILED",
            "Template migration requires a JSON object.",
        )
    return copied


def _migrate_v1_to_v2(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Migrate the version-one payload while preserving its skeleton meaning."""
    migrated = _copy_json_payload(payload)
    try:
        signature_payload = migrated["skeleton_signature"]
        if not isinstance(signature_payload, dict):
            raise TypeError("skeleton_signature must be an object")
        old_signature = SkeletonSignature.from_dict(signature_payload)
        new_signature = SkeletonSignature(
            version=TEMPLATE_VERSION,
            root_name=old_signature.root_name,
            joints=old_signature.joints,
            digest=_signature_digest(
                TEMPLATE_VERSION,
                old_signature.root_name,
                old_signature.joints,
            ),
        )
        migrated["version"] = TEMPLATE_VERSION
        migrated["skeleton_signature"] = new_signature.to_dict()
    except TemplateError as exc:
        raise _error(
            "TEMPLATE_MIGRATION_FAILED",
            "Version-one template could not be migrated to version two.",
            {
                "from_version": PREVIOUS_TEMPLATE_VERSION,
                "to_version": TEMPLATE_VERSION,
                "reason": exc.diagnostic.code,
            },
        ) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise _error(
            "TEMPLATE_MIGRATION_FAILED",
            "Version-one template could not be migrated to version two.",
            {"from_version": PREVIOUS_TEMPLATE_VERSION, "to_version": TEMPLATE_VERSION, "reason": str(exc)},
        ) from exc
    return migrated


def migrate_template_payload(
    payload: Mapping[str, Any],
    *,
    target_version: int = TEMPLATE_VERSION,
) -> dict[str, Any]:
    """Migrate a decoded template payload to the current schema version."""
    if not isinstance(payload, Mapping):
        raise _error("TEMPLATE_SCHEMA_INVALID", "Template JSON root must be an object.")
    if target_version != TEMPLATE_VERSION:
        raise _error(
            "UNSUPPORTED_TEMPLATE_VERSION",
            "This build can only migrate to its current template version.",
            {"target_version": target_version, "supported_version": TEMPLATE_VERSION},
        )
    try:
        source_version = payload["version"]
        if isinstance(source_version, bool) or int(source_version) != source_version:
            raise ValueError("version must be an integer")
        source_version = int(source_version)
    except (KeyError, TypeError, ValueError) as exc:
        raise _error(
            "TEMPLATE_SCHEMA_INVALID",
            "Template is missing its integer version.",
            {"reason": str(exc)},
        ) from exc
    if source_version == TEMPLATE_VERSION:
        return _copy_json_payload(payload)
    if source_version == PREVIOUS_TEMPLATE_VERSION:
        return _migrate_v1_to_v2(payload)
    raise _error(
        "UNSUPPORTED_TEMPLATE_VERSION",
        "Template version is not supported by this build.",
        {
            "version": source_version,
            "supported_version": TEMPLATE_VERSION,
            "migratable_versions": [PREVIOUS_TEMPLATE_VERSION],
        },
    )


def template_from_dict(payload: dict[str, Any]) -> TemplateDocument:
    """Validate a decoded JSON object and construct a template document."""
    payload = migrate_template_payload(payload)
    version = int(payload["version"])
    try:
        signature = SkeletonSignature.from_dict(payload["skeleton_signature"])
        mapping = _mapping_from_dict(payload["mapping"])
        offsets = _offsets_from_dict(payload["offsets"])
    except KeyError as exc:
        raise _error(
            "TEMPLATE_SCHEMA_INVALID",
            "Template is missing a required section.",
            {"section": str(exc)},
        ) from exc
    return TemplateDocument(version, signature, mapping, offsets)


def save_template(path: str | Path, document: TemplateDocument) -> None:
    """Atomically save a template without modifying the in-memory document."""
    if not isinstance(document, TemplateDocument):
        raise TypeError("document must be a TemplateDocument")
    destination = Path(path)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(document.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(destination)
    except OSError as exc:
        raise _error(
            "TEMPLATE_WRITE_FAILED",
            "Template could not be written; the current document was left unchanged.",
            {"path": str(destination), "reason": str(exc)},
        ) from exc
    finally:
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass


def load_template(path: str | Path) -> TemplateDocument:
    """Read and migrate a JSON template without modifying its source file."""
    source = Path(path)
    if not source.is_file():
        raise _error(
            "TEMPLATE_FILE_NOT_FOUND",
            "Template file does not exist.",
            {"path": str(source)},
        )
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise _error(
            "TEMPLATE_READ_FAILED",
            "Template JSON could not be read.",
            {"path": str(source), "reason": str(exc)},
        ) from exc
    if not isinstance(payload, dict):
        raise _error(
            "TEMPLATE_SCHEMA_INVALID",
            "Template JSON root must be an object.",
            {"path": str(source)},
        )
    return template_from_dict(payload)


def migrate_template_file(path: str | Path, destination: str | Path | None = None) -> Path:
    """Persist a migrated template only after it has loaded successfully."""
    source = Path(path)
    document = load_template(source)
    target = Path(destination) if destination is not None else source
    save_template(target, document)
    return target


def _template_name(value: str | Path) -> str:
    """Validate a repository key and prevent path traversal outside its roots."""
    candidate = Path(value)
    if not str(value).strip() or candidate.is_absolute() or len(candidate.parts) != 1:
        raise ValueError("template name must be a relative file name")
    if candidate.name in {".", ".."}:
        raise ValueError("template name must be a relative file name")
    return candidate.name


@dataclass(frozen=True)
class TemplateRepository:
    """Resolve project templates before the user-level default directory."""

    user_directory: str | Path
    project_directory: str | Path | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "user_directory", Path(self.user_directory))
        if self.project_directory is not None:
            object.__setattr__(self, "project_directory", Path(self.project_directory))

    @property
    def search_directories(self) -> tuple[Path, ...]:
        """Return project-first directories without duplicate paths."""
        directories: list[Path] = []
        if self.project_directory is not None:
            directories.append(self.project_directory)
        directories.append(self.user_directory)
        unique: list[Path] = []
        for directory in directories:
            if directory not in unique:
                unique.append(directory)
        return tuple(unique)

    def find(self, template_name: str | Path) -> Path:
        """Find a template by name, preferring the project directory."""
        name = _template_name(template_name)
        candidates = tuple(directory / name for directory in self.search_directories)
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        raise _error(
            "TEMPLATE_FILE_NOT_FOUND",
            "Template file does not exist in the project or user directories.",
            {"template_name": name, "searched": [str(item) for item in candidates]},
        )

    def load(self, template_name: str | Path) -> TemplateDocument:
        """Load the highest-priority matching template without moving either source."""
        return load_template(self.find(template_name))
