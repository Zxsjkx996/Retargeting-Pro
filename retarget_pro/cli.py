"""Command-line entry point for the Maya-side Retarget Pro workflow.

Run this module with Maya's Python, for example::

    mayapy -m retarget_pro.cli inspect --scene assets/v1_demo_scene.ma --json
    mayapy -m retarget_pro.cli retarget --scene assets/v1_demo_scene.ma \
        --source source:hips --target target:hips --start 1 --end 120 \
        --bake --export D:/exports/demo_retargeted.fbx

The module is importable by ordinary Python for parser/help tests; Maya is imported only when a
command is executed.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from pathlib import Path
from typing import Any, Sequence


def build_parser() -> argparse.ArgumentParser:
    """Build the stable command-line parser."""
    parser = argparse.ArgumentParser(
        prog="retarget-pro",
        description="Run Retarget Pro from Maya Python without opening the UI.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit one JSON result object instead of human-readable progress.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser(
        "inspect",
        help="Scan scene skeletons and show source/target recommendations.",
    )
    inspect_parser.add_argument(
        "--json", action="store_true", default=argparse.SUPPRESS,
        help="Emit JSON output for this command.",
    )
    inspect_parser.add_argument(
        "--scene", type=Path, help="Maya scene file to open before scanning."
    )

    retarget_parser = subparsers.add_parser(
        "retarget",
        help="Calculate a cache and optionally bake and export it.",
    )
    retarget_parser.add_argument(
        "--json", action="store_true", default=argparse.SUPPRESS,
        help="Emit JSON output for this command.",
    )
    retarget_parser.add_argument("--scene", type=Path, help="Maya scene file to open first.")
    retarget_parser.add_argument(
        "--source", help="Source skeleton root; defaults to recommendation."
    )
    retarget_parser.add_argument(
        "--target", help="Target skeleton root; defaults to recommendation."
    )
    retarget_parser.add_argument("--start", type=int, help="Inclusive start frame.")
    retarget_parser.add_argument("--end", type=int, help="Inclusive end frame.")
    retarget_parser.add_argument("--source-reference", type=int, help="Source reference frame.")
    retarget_parser.add_argument("--target-reference", type=int, help="Target reference frame.")
    retarget_parser.add_argument(
        "--in-place",
        action="store_true",
        help="Remove horizontal root travel while preserving vertical motion.",
    )
    retarget_parser.add_argument(
        "--bake",
        action="store_true",
        help="Write the calculated cache to the target in one undo chunk.",
    )
    retarget_parser.add_argument(
        "--replace-existing",
        action="store_true",
        help="Allow replacing target keys inside the selected frame range.",
    )
    retarget_parser.add_argument(
        "--export",
        type=Path,
        metavar="PATH",
        help="Export the baked target hierarchy to this FBX path.",
    )
    return parser


def _ensure_maya() -> Any:
    """Initialize Maya standalone when the CLI is not already running inside Maya."""
    import maya.cmds as cmds

    if not hasattr(cmds, "about"):
        import maya.standalone

        maya.standalone.initialize(name="python")
        import maya.cmds as initialized_cmds

        return initialized_cmds
    return cmds


def _open_scene(cmds: Any, scene: Path | None) -> None:
    """Open a requested scene and reject missing or unsupported paths early."""
    if scene is None:
        return
    scene_path = scene.expanduser().resolve()
    if not scene_path.is_file():
        raise ValueError("Scene file does not exist: {}".format(scene_path))
    cmds.file(str(scene_path), open=True, force=True)


def _playback_range(cmds: Any) -> tuple[int, int]:
    """Read Maya's inclusive playback range as integer frames."""
    start = int(round(float(cmds.playbackOptions(query=True, min=True))))
    end = int(round(float(cmds.playbackOptions(query=True, max=True))))
    return start, end


def _diagnostic_dict(diagnostic: Any) -> dict[str, Any]:
    return diagnostic.to_dict() if hasattr(diagnostic, "to_dict") else {
        "level": "blocking",
        "code": "CLI_ERROR",
        "message": str(diagnostic),
        "details": {},
    }


def _inspect_payload(cmds: Any) -> dict[str, Any]:
    from retarget_pro.maya_adapter import selection, scene_reader

    snapshots = scene_reader.scan_skeletons()
    recommendation = selection.recommend_scene_skeletons()
    return {
        "ok": True,
        "data": {
            "scene": str(cmds.file(query=True, sceneName=True) or ""),
            "skeletons": [snapshot.to_dict() for snapshot in snapshots],
            "selection": recommendation.to_dict(),
        },
        "warnings": [],
    }


def _retarget_payload(args: argparse.Namespace, cmds: Any, emit_progress: bool) -> dict[str, Any]:
    from retarget_pro.maya_adapter import selection, workflow

    recommendation = selection.recommend_scene_skeletons()
    source_root = args.source or recommendation.source_root
    target_root = args.target or recommendation.target_root
    if not source_root or not target_root:
        raise workflow.WorkflowError(
            _make_blocking(
                "MISSING_SKELETON_SELECTION",
                "The scene must contain distinct source and target skeleton roots.",
            )
        )
    playback_start, playback_end = _playback_range(cmds)
    start = playback_start if args.start is None else args.start
    end = playback_end if args.end is None else args.end
    events: list[dict[str, Any]] = []

    def progress(event: Any) -> None:
        events.append(event.to_dict())
        if emit_progress:
            print(
                "{}: {}/{}".format(event.stage.value, event.completed, event.total),
                file=sys.stderr,
            )

    result = workflow.calculate_workflow(
        source_root,
        target_root,
        start,
        end,
        source_reference_frame=args.source_reference,
        target_reference_frame=args.target_reference,
        preserve_horizontal=not args.in_place,
        progress_callback=progress,
    )
    payload: dict[str, Any] = {
        "ok": True,
        "data": {
            "scene": str(cmds.file(query=True, sceneName=True) or ""),
            "source_root": result.source_root,
            "target_root": result.target_root,
            "start_frame": result.start_frame,
            "end_frame": result.end_frame,
            "frame_count": len(result.cache.frames),
            "mapping": result.mapping.to_dict(),
            "root_scale_ratio": result.root_scale_ratio,
            "diagnostics": result.diagnostics.to_dict(),
            "progress_events": events,
            "baked": False,
            "exported": None,
        },
        "warnings": [item.to_dict() for item in result.warnings],
    }
    if args.export is not None and not args.bake:
        raise workflow.WorkflowError(
            _make_blocking(
                "EXPORT_REQUIRES_BAKE",
                "Use --bake together with --export so the exported target is "
                "the calculated result.",
            )
        )
    if args.bake:
        bake_result = workflow.bake_workflow(
            result,
            replace_existing=args.replace_existing,
            progress_callback=progress,
        )
        payload["data"]["baked"] = True
        payload["data"]["frames_written"] = bake_result.frames_written
    if args.export is not None:
        export_result = workflow.export_workflow(result, args.export)
        payload["data"]["exported"] = export_result.output_path
    return payload


def _make_blocking(code: str, message: str) -> Any:
    from retarget_pro.core.types import Diagnostic

    return Diagnostic.blocking(code, message)


def run(args: argparse.Namespace) -> dict[str, Any]:
    """Execute one parsed command and return the unified JSON-compatible result."""
    cmds = _ensure_maya()
    _open_scene(cmds, args.scene)
    if args.command == "inspect":
        return _inspect_payload(cmds)
    return _retarget_payload(args, cmds, emit_progress=not args.json)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.json:
            # Maya commands and FBX plug-ins can write incidental progress text to Python stdout.
            # Keep the machine-readable channel limited to the final result object.
            with contextlib.redirect_stdout(io.StringIO()):
                payload = run(args)
        else:
            payload = run(args)
    except Exception as exc:
        diagnostic = getattr(exc, "diagnostic", exc)
        payload = {"ok": False, "error": _diagnostic_dict(diagnostic)}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    elif payload.get("ok"):
        data = payload["data"]
        print("Retarget Pro completed: {} -> {} (frames {}-{})".format(
            data.get("source_root"), data.get("target_root"),
            data.get("start_frame"), data.get("end_frame"),
        ))
        if data.get("baked"):
            print("Baked frames: {}".format(data.get("frames_written")))
        if data.get("exported"):
            print("Exported: {}".format(data.get("exported")))
        warning_count = len(payload.get("warnings", []))
        if warning_count:
            print("Warnings: {}".format(warning_count))
    else:
        error = payload["error"]
        print("{}: {}".format(error["code"], error["message"]), file=sys.stderr)
    return 0 if payload.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
