"""Generate local assets for manual single-pair and batch retargeting checks.

Run with Maya's Python interpreter::

    mayapy tools/generate_manual_retarget_assets.py

The source scene is procedural and contains no third-party content. The generated package is
intended for local QA and is excluded from the public release package by DEC-15.
"""

from __future__ import annotations

from pathlib import Path

import maya.cmds as cmds
import maya.standalone


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BASE_SCENE = PROJECT_ROOT / "assets" / "v1_120fps_demo_scene.ma"
OUTPUT_ROOT = PROJECT_ROOT / "assets" / "manual_retarget_test"
SCENE_PATH = OUTPUT_ROOT / "manual_retarget_test_scene.ma"
SINGLE_DIR = OUTPUT_ROOT / "single_pair"
BATCH_DIR = OUTPUT_ROOT / "batch_inputs"
FRAME_START = 1
FRAME_END = 1200
KEY_STEP = 60


def _open_scene(path: Path) -> None:
    """Open a Maya ASCII scene and restore the manual-test timeline contract."""
    cmds.file(str(path), open=True, force=True, type="mayaAscii")
    cmds.currentUnit(time="120fps")
    cmds.playbackOptions(
        min=FRAME_START,
        max=FRAME_END,
        animationStartTime=FRAME_START,
        animationEndTime=FRAME_END,
    )


def _key_frames() -> list[int]:
    frames = list(range(FRAME_START, FRAME_END + 1, KEY_STEP))
    if frames[-1] != FRAME_END:
        frames.append(FRAME_END)
    return frames


def _offset_animation(node: str, attribute: str, offset: float) -> None:
    """Add a low-frequency pose offset while retaining the source curve shape."""
    for frame in _key_frames():
        value = float(cmds.getAttr("{}.{}".format(node, attribute), time=frame))
        cmds.setKeyframe(node, attribute=attribute, time=frame, value=value + offset)
    cmds.keyTangent(node, attribute=attribute, inTangentType="auto", outTangentType="auto")


def _save_manual_scene() -> None:
    """Save a clean source/target scene for the single-pair workflow."""
    _open_scene(BASE_SCENE)
    cmds.file(rename=str(SCENE_PATH))
    cmds.file(save=True, type="mayaAscii")


def _export(root_joint: str, path: Path) -> None:
    """Export one complete joint hierarchy through the product FBX adapter."""
    from retarget_pro.maya_adapter.exporter import export_fbx

    cmds.currentTime(FRAME_START, edit=True)
    export_fbx(root_joint, output_path=path)


def _export_single_pair() -> None:
    _open_scene(SCENE_PATH)
    _export("source:hips", SINGLE_DIR / "single_source.fbx")
    _export("target:hips", SINGLE_DIR / "single_target_reference.fbx")


def _export_batch_inputs() -> None:
    variants = (
        ("batch_walk_compound.fbx", None),
        ("batch_turn_compound.fbx", ("source:hips", "rotateY", 15.0)),
        ("batch_gesture_compound.fbx", ("source:right_upper_arm", "rotateZ", 24.0)),
    )
    for filename, change in variants:
        _open_scene(SCENE_PATH)
        if change is not None:
            _offset_animation(*change)
        _export("source:hips", BATCH_DIR / filename)


def generate() -> Path:
    """Create the scene and FBX files used by manual retargeting acceptance."""
    if not BASE_SCENE.is_file():
        raise RuntimeError("Base 120fps scene is missing: {}".format(BASE_SCENE))
    SINGLE_DIR.mkdir(parents=True, exist_ok=True)
    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    _save_manual_scene()
    _export_single_pair()
    _export_batch_inputs()
    return OUTPUT_ROOT


if __name__ == "__main__":
    maya.standalone.initialize(name="python")
    try:
        root = generate()
        print("MANUAL_RETARGET_ASSETS|{}".format(root))
        for path in sorted(root.rglob("*")):
            if path.is_file():
                print("  {} ({} bytes)".format(path.relative_to(root), path.stat().st_size))
    finally:
        maya.standalone.uninitialize()
