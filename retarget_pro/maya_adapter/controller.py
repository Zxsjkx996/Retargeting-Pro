"""UI-neutral Maya workflow controller.

The controller accepts primitive workflow values and delegates all scene work to the existing
Maya adapter modules.  PySide widgets and presentation strings stay outside this module so the
same operations can be called by the UI, the command-line entry point, or a future batch runner.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from retarget_pro.core.types import (
    AnimationConflict,
    Diagnostic,
    DiagnosticSummary,
    MappingSet,
    OffsetSettings,
    ProgressEvent,
)
from retarget_pro.core import grounding
from retarget_pro.core import report as report_core
from retarget_pro.core import pose_candidates
from retarget_pro.core import mapping as mapping_core
from retarget_pro.maya_adapter import ground, preview, scene_reader, selection, template_io, workflow


@dataclass
class ControllerState:
    """Mutable session state owned by one UI or command-line workflow session."""

    workflow_result: workflow.WorkflowResult | None = None
    preview_controller: preview.PreviewController | None = None
    last_diagnostics: DiagnosticSummary = DiagnosticSummary()


class WorkflowController:
    """Coordinate adapter operations without depending on Qt or UI state."""

    def __init__(self) -> None:
        self.state = ControllerState()

    def inspect_scene(self) -> selection.SkeletonSelection:
        """Scan the current Maya scene and return recommended source/target roots."""
        return selection.recommend_scene_skeletons()

    def inspect_mapping(
        self, source_root: str, target_root: str
    ) -> tuple[mapping_core.MappingResult, tuple[str, ...], tuple[str, ...]]:
        """Return automatic mapping and source/target choices for review."""
        source_snapshot = scene_reader.read_skeleton(source_root)
        target_snapshot = scene_reader.read_skeleton(target_root)
        return (
            mapping_core.map_skeletons(source_snapshot, target_snapshot),
            tuple(joint.name for joint in source_snapshot.joints),
            tuple(joint.name for joint in target_snapshot.joints),
        )

    def find_pose_candidates(
        self,
        source_root: str,
        start_frame: int,
        end_frame: int,
    ) -> pose_candidates.PoseCandidateResult:
        """Score sampled source frames for T/A reference-pose candidates."""
        snapshot = scene_reader.read_skeleton(source_root)
        mapping_result = mapping_core.map_skeletons(snapshot, snapshot)
        role_joints = {
            role: entries[0].source_joint
            for role, entries in mapping_result.role_entries.items()
            if entries
        }
        frames: list[pose_candidates.PoseFrame] = []
        for frame in range(int(start_frame), int(end_frame) + 1):
            samples = {
                sample.joint_name: sample
                for sample in scene_reader.sample_joint_transforms(source_root, frame)
            }
            positions = {
                role: tuple(
                    float(sample.world_matrix[index])
                    for index in (3, 7, 11)
                )
                for role, joint in role_joints.items()
                if (sample := samples.get(joint)) is not None
            }
            frames.append(pose_candidates.PoseFrame(frame, positions))
        return pose_candidates.find_reference_pose_candidates(frames)

    def save_template(
        self,
        source_root: str,
        target_root: str,
        mapping: MappingSet,
        name: str,
        offsets: OffsetSettings | None = None,
    ) -> Path:
        """Save a reviewed mapping template through the Maya adapter."""
        return template_io.save_mapping_template(
            source_root, target_root, mapping, name, offsets
        )

    def load_template(
        self,
        source_root: str,
        target_root: str,
        name: str,
    ) -> template_io.TemplateApplication:
        """Load and resolve a project-first template for the selected skeletons."""
        return template_io.load_mapping_template(source_root, target_root, name)

    def calculate(
        self,
        source_root: str,
        target_root: str,
        start_frame: int,
        end_frame: int,
        *,
        source_reference_frame: int | None = None,
        target_reference_frame: int | None = None,
        preserve_horizontal: bool = True,
        offset_settings: OffsetSettings | None = None,
        mapping_override: MappingSet | None = None,
        apply_grounding: bool = True,
        ground_offset: float = 0.0,
        ground_reference: grounding.GroundReference | None = None,
        ground_reference_node: str | None = None,
        apply_ankle_compensation: bool = False,
        simplify_root_motion_enabled: bool = False,
        simplification_profile: str = "baseline",
        progress_callback: Callable[[ProgressEvent], None] | None = None,
    ) -> workflow.WorkflowResult:
        """Build a cache through the adapter and store it for preview, bake, or export."""
        sampled_ground = ground.sample_ground_reference(ground_reference_node)
        selected_ground = ground_reference or sampled_ground.reference
        result = workflow.calculate_workflow(
            source_root,
            target_root,
            start_frame,
            end_frame,
            source_reference_frame=source_reference_frame,
            target_reference_frame=target_reference_frame,
            preserve_horizontal=preserve_horizontal,
            offset_settings=offset_settings,
            mapping_override=mapping_override,
            apply_grounding=apply_grounding,
            ground_offset=ground_offset,
            ground_reference=selected_ground,
            apply_ankle_compensation=apply_ankle_compensation,
            simplify_root_motion_enabled=simplify_root_motion_enabled,
            simplification_profile=simplification_profile,
            progress_callback=progress_callback,
        )
        if sampled_ground.diagnostics:
            result = replace(
                result,
                diagnostics=DiagnosticSummary(
                    result.diagnostics.diagnostics + sampled_ground.diagnostics
                ),
            )
        self.state.workflow_result = result
        self.state.last_diagnostics = result.diagnostics
        return result

    def start_preview(self) -> preview.PreviewController:
        """Start zero-keyframe preview for the last calculated cache."""
        result = self._require_result()
        self.stop_preview()
        controller = preview.PreviewController(result.cache, root_joint=result.target_root)
        controller.start()
        self.state.preview_controller = controller
        return controller

    def stop_preview(self) -> None:
        """Stop preview and restore all Maya attributes changed by the preview driver."""
        controller = self.state.preview_controller
        self.state.preview_controller = None
        if controller is not None:
            controller.stop()

    def bake(
        self,
        *,
        replace_existing: bool = False,
        progress_callback: Callable[[ProgressEvent], None] | None = None,
    ) -> object:
        """Bake the last calculated cache through the atomic adapter."""
        result = self._require_result()
        self.stop_preview()
        return workflow.bake_workflow(
            result,
            replace_existing=replace_existing,
            progress_callback=progress_callback,
        )

    def inspect_target_conflict(self) -> AnimationConflict:
        """Inspect mapped target channels in the calculated frame range before baking."""
        result = self._require_result()
        joints = tuple(
            sorted({transform.joint_name for frame in result.cache.frames for transform in frame.transforms})
        )
        return selection.inspect_target_animation(
            result.target_root,
            result.start_frame,
            result.end_frame,
            joint_names=joints,
        )

    def build_grounding_report(self) -> report_core.GroundingAcceptanceReport:
        """Build the quantitative report for the last grounded workflow result."""
        result = self._require_result()
        if result.grounding_result is None:
            diagnostic = Diagnostic.blocking(
                "GROUNDING_REPORT_NOT_AVAILABLE",
                "A quantitative report requires grounding to be enabled during calculation.",
            )
            raise workflow.WorkflowError(diagnostic)
        return report_core.build_grounding_report(result.grounding_result)

    def export(self, output_path: str | Path) -> object:
        """Export the target hierarchy from the last workflow result."""
        result = self._require_result()
        return workflow.export_workflow(result, output_path)

    def close(self) -> None:
        """Stop a running preview and release controller-owned Maya callbacks."""
        self.stop_preview()

    def _require_result(self) -> workflow.WorkflowResult:
        result = self.state.workflow_result
        if result is None:
            diagnostic = Diagnostic.blocking(
                "WORKFLOW_NOT_CALCULATED",
                "Calculate a retarget cache before using this action.",
            )
            raise workflow.WorkflowError(diagnostic)
        return result
