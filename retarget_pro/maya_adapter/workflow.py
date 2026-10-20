"""Maya-side orchestration for the non-UI V1 retarget workflow."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

from retarget_pro.core import ankle_grounding, curve_simplify, grounding, mapping as mapping_core
from retarget_pro.core import offsets, retarget
from retarget_pro.core import root_motion
from retarget_pro.core.job import JobConfig, RetargetJob
from retarget_pro.core.types import (
    Diagnostic,
    DiagnosticSummary,
    CacheFrame,
    FrameTransform,
    OffsetSettings,
    ProgressEvent,
    RetargetCache,
    MappingSet,
)
from retarget_pro.maya_adapter import baker, exporter, scene_reader


class WorkflowError(RuntimeError):
    """Raised when the adapter workflow cannot reach a safe cache result."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class WorkflowResult:
    """Calculated V1 cache and diagnostics before optional Maya side effects."""

    source_root: str
    target_root: str
    start_frame: int
    end_frame: int
    mapping: mapping_core.MappingResult
    cache: RetargetCache
    diagnostics: DiagnosticSummary
    root_scale_ratio: float
    grounding_result: grounding.GroundingResult | None = None
    ankle_grounding_result: ankle_grounding.AnkleGroundingResult | None = None
    root_motion_curve: root_motion.RootMotionCurve | None = None
    simplification_result: curve_simplify.SimplificationResult | None = None

    @property
    def warnings(self) -> tuple[Diagnostic, ...]:
        """Return non-blocking diagnostics collected during calculation."""
        return self.diagnostics.warnings + self.diagnostics.info


def _error(code: str, message: str, details: dict[str, object] | None = None) -> WorkflowError:
    return WorkflowError(Diagnostic.blocking(code, message, details or {}))


def _validate_range(start_frame: int, end_frame: int) -> tuple[int, int]:
    if isinstance(start_frame, bool) or isinstance(end_frame, bool):
        raise _error("INVALID_FRAME_RANGE", "Workflow frame range values must be integers.")
    if int(start_frame) != start_frame or int(end_frame) != end_frame:
        raise _error("INVALID_FRAME_RANGE", "Workflow frame range values must be integers.")
    start, end = int(start_frame), int(end_frame)
    if start > end:
        raise _error(
            "INVALID_FRAME_RANGE",
            "Workflow frame range start must not exceed end.",
            {"start_frame": start, "end_frame": end},
        )
    return start, end


def _matrix_position(matrix: tuple[float, ...]) -> tuple[float, float, float]:
    return (float(matrix[3]), float(matrix[7]), float(matrix[11]))


def _root_motion_cache(
    cache: RetargetCache,
    source_samples: Mapping[int, Mapping[str, object]],
    source_reference: Mapping[str, tuple[float, ...]],
    target_reference: Mapping[str, tuple[float, ...]],
    source_root: str,
    target_root: str,
    ratio: float,
    preserve_horizontal: bool,
) -> RetargetCache:
    source_reference_position = _matrix_position(source_reference[source_root])
    target_reference_position = _matrix_position(target_reference[target_root])
    frames: list[CacheFrame] = []
    for cache_frame in cache.frames:
        root_transform = next(
            (item for item in cache_frame.transforms if item.joint_name == target_root),
            None,
        )
        current = source_samples[cache_frame.frame][source_root]
        if root_transform is None or not hasattr(current, "world_matrix"):
            raise _error(
                "ROOT_TRANSFORM_MISSING",
                "Workflow cache is missing the mapped Root transform.",
                {"frame": cache_frame.frame, "target_root": target_root},
            )
        updated_translation = retarget.retarget_root_translation(
            source_reference_position,
            _matrix_position(current.world_matrix),
            target_reference_position,
            ratio,
            preserve_horizontal=preserve_horizontal,
        )
        transforms = tuple(
            FrameTransform(
                item.joint_name,
                item.rotation,
                updated_translation if item.joint_name == target_root else item.translation,
            )
            for item in cache_frame.transforms
        )
        frames.append(CacheFrame(cache_frame.frame, transforms))
    return RetargetCache(frames=tuple(frames))


def _grounding_foot_samples(
    cache: RetargetCache,
    source_samples: Mapping[int, Mapping[str, object]],
    source_reference: Mapping[str, tuple[float, ...]],
    target_reference: Mapping[str, tuple[float, ...]],
    source_root: str,
    target_root: str,
    foot_pairs: Mapping[str, str],
    ratio: float,
) -> tuple[dict[int, dict[str, tuple[float, float, float]]], dict[str, tuple[float, float, float]]]:
    """Estimate target foot world positions from source foot motion and Root output.

    The cache stores target local rotations and Root translation, while grounding needs world
    positions before the Root correction.  The source foot displacement relative to its Root is
    scaled to the target reference proportions and combined with the cached target Root motion.
    """
    source_reference_root = _matrix_position(source_reference[source_root])
    target_reference_root = _matrix_position(target_reference[target_root])
    reference_feet = {
        target_foot: _matrix_position(target_reference[target_foot])
        for source_foot, target_foot in foot_pairs.items()
    }
    samples: dict[int, dict[str, tuple[float, float, float]]] = {}
    for cache_frame in cache.frames:
        root_transform = next(
            item for item in cache_frame.transforms if item.joint_name == target_root
        )
        source_frame = source_samples[cache_frame.frame]
        source_root_current = _matrix_position(source_frame[source_root].world_matrix)
        target_root_delta = tuple(
            root_transform.translation[index] - target_reference_root[index]
            for index in range(3)
        )
        positions: dict[str, tuple[float, float, float]] = {}
        for source_foot, target_foot in foot_pairs.items():
            source_foot_current = _matrix_position(source_frame[source_foot].world_matrix)
            source_foot_reference = _matrix_position(source_reference[source_foot])
            relative_delta = tuple(
                (source_foot_current[index] - source_foot_reference[index])
                - (source_root_current[index] - source_reference_root[index])
                for index in range(3)
            )
            positions[target_foot] = tuple(
                reference_feet[target_foot][index]
                + relative_delta[index] * ratio
                + target_root_delta[index]
                for index in range(3)
            )
        samples[cache_frame.frame] = positions
    return samples, reference_feet


def _ankle_vectors(
    target_snapshot: object,
    target_reference: Mapping[str, tuple[float, ...]],
    ankle_joints: Mapping[str, str],
) -> dict[str, tuple[float, float, float]]:
    """Build ankle-to-child vectors for the optional compensation pass."""
    children_by_parent: dict[str, list[str]] = {}
    for joint in target_snapshot.joints:
        if joint.parent is not None:
            children_by_parent.setdefault(joint.parent, []).append(joint.name)
    vectors: dict[str, tuple[float, float, float]] = {}
    for foot, ankle in ankle_joints.items():
        children = children_by_parent.get(ankle, [])
        child = next((name for name in children if name in target_reference), None)
        if child is None or ankle not in target_reference:
            continue
        ankle_position = _matrix_position(target_reference[ankle])
        child_position = _matrix_position(target_reference[child])
        vectors[foot] = tuple(
            child_position[index] - ankle_position[index] for index in range(3)
        )
    return vectors


def calculate_workflow(
    source_root: str,
    target_root: str,
    start_frame: int,
    end_frame: int,
    *,
    source_reference_frame: int | None = None,
    target_reference_frame: int | None = None,
    offset_settings: OffsetSettings | None = None,
    preserve_horizontal: bool = True,
    mapping_override: MappingSet | None = None,
    apply_grounding: bool = True,
    ground_offset: float = 0.0,
    ground_reference: grounding.GroundReference | None = None,
    apply_ankle_compensation: bool = False,
    simplify_root_motion_enabled: bool = False,
    simplification_profile: str = "baseline",
    progress_callback: Callable[[ProgressEvent], None] | None = None,
) -> WorkflowResult:
    """Calculate a complete non-UI V1 cache from the current Maya scene."""
    start, end = _validate_range(start_frame, end_frame)
    if mapping_override is not None and not isinstance(mapping_override, MappingSet):
        raise _error(
            "INVALID_MAPPING",
            "Workflow mapping override must be a MappingSet value.",
        )
    source_reference_frame = start if source_reference_frame is None else source_reference_frame
    target_reference_frame = start if target_reference_frame is None else target_reference_frame
    source_snapshot = scene_reader.read_skeleton(source_root)
    target_snapshot = scene_reader.read_skeleton(target_root)
    source_root = source_snapshot.root_name
    target_root = target_snapshot.root_name
    mapping_result = mapping_core.map_skeletons(source_snapshot, target_snapshot)
    if not mapping_result.ok and mapping_override is None:
        missing = sorted(
            set(mapping_result.missing_source_roles + mapping_result.missing_target_roles)
        )
        raise _error(
            "INCOMPLETE_MAPPING",
            "Automatic mapping is missing required humanoid roles.",
            {"roles": missing, "mapping": mapping_result.to_dict()},
        )

    if mapping_override is not None:
        validation = mapping_core.validate_mapping_override(
            source_snapshot,
            target_snapshot,
            mapping_override,
        )
        if not validation.ok:
            if validation.invalid_source_joints or validation.invalid_target_joints:
                raise _error(
                    "MAPPING_JOINT_NOT_FOUND",
                    "Reviewed mapping references a joint absent from the selected skeleton.",
                    {
                        "source_joints": list(validation.invalid_source_joints),
                        "target_joints": list(validation.invalid_target_joints),
                        "mapping": validation.to_dict(),
                    },
                )
            if validation.duplicate_target_joints:
                raise _error(
                    "DUPLICATE_TARGET_MAPPING",
                    "Reviewed mapping assigns one target joint more than once.",
                    {
                        "target_joints": list(validation.duplicate_target_joints),
                        "mapping": validation.to_dict(),
                    },
                )
            if validation.role_mismatches:
                raise _error(
                    "MAPPING_ROLE_MISMATCH",
                    "Reviewed mapping pairs source and target joints with different roles.",
                    {"pairs": [list(item) for item in validation.role_mismatches]},
                )
            missing = sorted(
                set(validation.missing_source_roles + validation.missing_target_roles)
            )
            raise _error(
                "INCOMPLETE_MAPPING",
                "Reviewed mapping is missing required humanoid roles.",
                {
                    "roles": missing,
                    "missing_source_roles": list(validation.missing_source_roles),
                    "missing_target_roles": list(validation.missing_target_roles),
                    "mapping": validation.to_dict(),
                },
            )
        if validation.mapping is None:  # pragma: no cover - guarded by validation.ok
            raise _error("INVALID_MAPPING", "Reviewed mapping could not be constructed.")
        mapping_result = mapping_core.MappingResult(
            mapping=validation.mapping,
            role_entries=validation.role_entries,
            missing_source_roles=validation.missing_source_roles,
            missing_target_roles=validation.missing_target_roles,
        )

    source_pose, target_pose = scene_reader.sample_reference_poses(
        source_root,
        int(source_reference_frame),
        target_root,
        int(target_reference_frame),
    )
    source_samples = {
        frame: {
            sample.joint_name: sample
            for sample in scene_reader.sample_joint_transforms(source_root, frame)
        }
        for frame in range(start, end + 1)
    }
    active_mapping = mapping_result.mapping
    job = RetargetJob(
        source_snapshot,
        target_snapshot,
        active_mapping,
        config=JobConfig(root_joint=source_root),
    )
    result = job.run(
        source_pose,
        target_pose,
        source_samples,
        progress_callback=progress_callback,
    )
    if result.cache is None:
        diagnostic = result.diagnostics[0] if result.diagnostics else Diagnostic.blocking(
            "WORKFLOW_CALCULATION_FAILED",
            "Retarget calculation returned no cache.",
        )
        raise WorkflowError(diagnostic)

    role_names = {entry.source_joint: entry.target_joint for entry in active_mapping.entries}
    source_feet = [entry.source_joint for entry in mapping_result.role_entries.get("left_foot", ())]
    source_feet += [
        entry.source_joint for entry in mapping_result.role_entries.get("right_foot", ())
    ]
    target_feet = [role_names[name] for name in source_feet if name in role_names]
    source_height = retarget.reference_height(
        _matrix_position(source_pose.matrices[source_root]),
        [_matrix_position(source_pose.matrices[name]) for name in source_feet],
    )
    target_height = retarget.reference_height(
        _matrix_position(target_pose.matrices[target_root]),
        [_matrix_position(target_pose.matrices[name]) for name in target_feet],
    )
    ratio = retarget.root_scale_ratio(source_height, target_height)
    cache = _root_motion_cache(
        result.cache,
        source_samples,
        source_pose.matrices,
        target_pose.matrices,
        source_root,
        target_root,
        ratio,
        preserve_horizontal,
    )
    settings = offset_settings or OffsetSettings()
    cache = offsets.apply_cache_offsets(cache, settings)
    grounding_result: grounding.GroundingResult | None = None
    ankle_result: ankle_grounding.AnkleGroundingResult | None = None
    grounding_diagnostics: tuple[Diagnostic, ...] = ()
    if apply_grounding:
        foot_pairs = {
            source_foot: role_names[source_foot]
            for source_foot in source_feet
            if source_foot in role_names and source_foot in source_pose.matrices
        }
        if not foot_pairs:
            raise _error(
                "GROUNDING_FEET_MISSING",
                "Grounding requires at least one mapped foot joint.",
            )
        foot_samples, reference_feet = _grounding_foot_samples(
            cache,
            source_samples,
            source_pose.matrices,
            target_pose.matrices,
            source_root,
            target_root,
            foot_pairs,
            ratio,
        )
        grounding_result = grounding.ground_cache(
            cache,
            foot_samples,
            reference_feet,
            target_root,
            ground_offset=ground_offset,
            ground_reference=ground_reference,
        )
        if grounding_result.cache is None:  # pragma: no cover - core contract guard
            raise _error("GROUNDING_CACHE_MISSING", "Grounding did not return a cache.")
        cache = grounding_result.cache
        grounding_diagnostics = grounding_result.diagnostics
        if apply_ankle_compensation:
            ankle_joints = {
                source_foot: role_names[source_foot]
                for source_foot in source_feet
                if source_foot in role_names
            }
            vectors = _ankle_vectors(target_snapshot, target_pose.matrices, ankle_joints)
            foot_vectors_by_frame = {
                cache_frame.frame: dict(vectors) for cache_frame in cache.frames
            }
            ankle_result = ankle_grounding.compensate_ankle_rotation(
                cache,
                grounding_result,
                ankle_joints,
                foot_vectors_by_frame,
                config=ankle_grounding.AnkleGroundingConfig(enabled=True),
            )
            cache = ankle_result.cache
            grounding_diagnostics = grounding_diagnostics + ankle_result.diagnostics
    root_motion_curve = root_motion.extract_root_motion(cache, target_root)
    simplification_result = curve_simplify.simplify_root_motion(
        cache,
        target_root,
        config=curve_simplify.SimplificationConfig(
            enabled=simplify_root_motion_enabled,
            profile=simplification_profile,
        ),
    )
    diagnostics = DiagnosticSummary(
        tuple(mapping_result.warnings)
        + grounding_diagnostics
        + simplification_result.diagnostics
    )
    return WorkflowResult(
        source_root=source_root,
        target_root=target_root,
        start_frame=start,
        end_frame=end,
        mapping=mapping_result,
        cache=cache,
        diagnostics=diagnostics,
        root_scale_ratio=ratio,
        grounding_result=grounding_result,
        ankle_grounding_result=ankle_result,
        root_motion_curve=root_motion_curve,
        simplification_result=simplification_result,
    )


def bake_workflow(
    result: WorkflowResult,
    *,
    replace_existing: bool = False,
    progress_callback: Callable[[ProgressEvent], None] | None = None,
) -> baker.BakeResult:
    """Bake a calculated workflow result through the existing atomic Maya adapter."""
    return baker.bake_cache(
        result.cache,
        root_joint=result.target_root,
        frame_range=(result.start_frame, result.end_frame),
        replace_existing=replace_existing,
        root_keyframes=(
            result.simplification_result.kept_frames
            if result.simplification_result is not None
            else None
        ),
        progress_callback=progress_callback,
    )


def export_workflow(result: WorkflowResult, output_path: str | Path) -> exporter.FbxExportResult:
    """Export the target hierarchy after a successful workflow bake."""
    return exporter.export_fbx(result.target_root, output_path)
