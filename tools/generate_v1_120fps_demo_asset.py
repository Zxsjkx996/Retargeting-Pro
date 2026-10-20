"""Generate a long, low-frequency V1 validation scene for Maya 2026.

Run with Maya's Python interpreter::

    mayapy tools/generate_v1_120fps_demo_asset.py

The scene is procedural and local-only. It contains a complete source rig, a smaller target rig
with fewer optional joints, and 1,200 frames at 120 FPS (about ten seconds).
"""

from __future__ import annotations

import math
from pathlib import Path

import maya.cmds as cmds
import maya.standalone


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ASSET_PATH = PROJECT_ROOT / "assets" / "v1_120fps_demo_scene.ma"
FRAME_START = 1
FRAME_END = 1200
KEY_STEP = 60
TIME_UNIT = "120fps"


def _joint(name: str, position: tuple[float, float, float], parent: str | None = None) -> str:
    """Create one joint at a world-space position."""
    if parent:
        cmds.select(parent, replace=True)
    else:
        cmds.select(clear=True)
    return str(cmds.joint(name=name, position=position))


def _create_skeleton(
    namespace: str,
    *,
    scale: float,
    offset_x: float,
    compact_target: bool = False,
) -> dict[str, str]:
    """Create source or target joints, optionally omitting target optional joints."""
    cmds.namespace(add=namespace)
    cmds.namespace(setNamespace=namespace)
    joints: dict[str, str] = {}

    def add(role: str, position: tuple[float, float, float], parent: str | None = None) -> str:
        joint = _joint(role, tuple(offset_x + value if axis == 0 else value
                                    for axis, value in enumerate(position)), parent)
        joints[role] = joint
        return joint

    hips = add("hips", (0.0, 10.0 * scale, 0.0))
    spine = add("spine", (0.0, 14.0 * scale, 0.0), hips)
    chest = add("chest", (0.0, 18.0 * scale, 0.0), spine)
    neck = add("neck", (0.0, 21.0 * scale, 0.0), chest)
    add("head", (0.0, 24.0 * scale, 0.0), neck)

    for side, sign in (("left", 1.0), ("right", -1.0)):
        arm_parent = chest
        if not compact_target:
            arm_parent = add(
                "{}_clavicle".format(side),
                (2.0 * sign * scale, 19.0 * scale, 0.0),
                chest,
            )
        upper_arm = add(
            "{}_upper_arm".format(side),
            (5.0 * sign * scale, 19.0 * scale, 0.0),
            arm_parent,
        )
        lower_arm = add(
            "{}_lower_arm".format(side),
            (8.0 * sign * scale, 18.0 * scale, 0.0),
            upper_arm,
        )
        if not compact_target:
            add("{}_hand".format(side), (10.0 * sign * scale, 17.0 * scale, 0.0), lower_arm)

        upper_leg = add(
            "{}_upper_leg".format(side),
            (2.5 * sign * scale, 7.0 * scale, 0.0),
            hips,
        )
        lower_leg = add(
            "{}_lower_leg".format(side),
            (2.5 * sign * scale, 3.0 * scale, 0.0),
            upper_leg,
        )
        foot = add(
            "{}_foot".format(side),
            (2.5 * sign * scale, 0.7 * scale, 1.0 * scale),
            lower_leg,
        )
        if not compact_target:
            add("{}_toe".format(side), (2.5 * sign * scale, 0.5 * scale, 2.2 * scale), foot)

    cmds.namespace(setNamespace=":")
    return joints


def _key(node: str, attribute: str, frame: int, value: float) -> None:
    """Write one animation key in degrees or scene units as required by Maya."""
    cmds.setKeyframe(node, attribute=attribute, time=frame, value=value)


def _animate_source(joints: dict[str, str]) -> None:
    """Create broad, coordinated movement with keys spaced half a second apart."""
    key_frames = list(range(FRAME_START, FRAME_END + 1, KEY_STEP))
    if key_frames[-1] != FRAME_END:
        key_frames.append(FRAME_END)

    for frame in key_frames:
        progress = (frame - FRAME_START) / float(FRAME_END - FRAME_START)
        cycle = 2.0 * math.pi * progress * 2.5
        turn = 2.0 * math.pi * progress * 0.65
        stride = 32.0 + 8.0 * math.sin(turn * 0.5)
        root_x = 7.0 * math.sin(turn) + 3.0 * math.sin(turn * 0.5)
        root_z = 86.0 * progress + 8.0 * math.sin(turn)
        root_y = -0.35 + 0.55 * math.sin(cycle * 2.0)
        _key(joints["hips"], "translateX", frame, -35.0 + root_x)
        _key(joints["hips"], "translateY", frame, 10.0 + root_y)
        _key(joints["hips"], "translateZ", frame, root_z)
        _key(joints["hips"], "rotateY", frame, 8.0 * math.sin(turn))
        _key(joints["hips"], "rotateZ", frame, 3.0 * math.sin(cycle))

        torso_lean = 5.0 * math.sin(turn + 0.35)
        _key(joints["spine"], "rotateX", frame, torso_lean)
        _key(joints["chest"], "rotateX", frame, -torso_lean * 0.6)
        _key(joints["chest"], "rotateZ", frame, 4.0 * math.sin(turn))
        _key(joints["neck"], "rotateY", frame, 5.0 * math.sin(turn + 0.5))
        _key(joints["head"], "rotateY", frame, -3.0 * math.sin(turn + 0.5))

        for side, sign in (("left", 1.0), ("right", -1.0)):
            phase = cycle + (0.5 * math.pi if sign > 0 else -0.5 * math.pi)
            leg_swing = stride * math.sin(phase)
            knee = 10.0 + 18.0 * max(0.0, math.sin(phase))
            arm_swing = 22.0 * math.sin(phase + math.pi)
            _key(joints["{}_upper_leg".format(side)], "rotateX", frame, leg_swing)
            _key(joints["{}_lower_leg".format(side)], "rotateX", frame, knee)
            _key(joints["{}_foot".format(side)], "rotateX", frame, -knee * 0.25)
            if "{}_clavicle".format(side) in joints:
                _key(joints["{}_clavicle".format(side)], "rotateZ", frame, -sign * 4.0)
            _key(joints["{}_upper_arm".format(side)], "rotateZ", frame, arm_swing * sign)
            _key(joints["{}_lower_arm".format(side)], "rotateZ", frame, arm_swing * 0.35 * sign)
            if "{}_hand".format(side) in joints:
                _key(joints["{}_hand".format(side)], "rotateY", frame, 8.0 * math.sin(phase))

        gesture = max(0.0, math.sin(math.pi * (progress - 0.58) / 0.24))
        _key(joints["right_upper_arm"], "rotateZ", frame, -18.0 + 58.0 * gesture)
        _key(joints["right_lower_arm"], "rotateZ", frame, 12.0 - 35.0 * gesture)
        _key(joints["right_hand"], "rotateY", frame, 18.0 * gesture)

    cmds.keyTangent(list(joints.values()), inTangentType="auto", outTangentType="auto")


def _add_ground() -> None:
    """Add a neutral comparison plane."""
    cmds.polyPlane(
        name="comparison_ground_120fps",
        width=240.0,
        height=240.0,
        subdivisionsX=1,
        subdivisionsY=1,
    )
    cmds.setAttr("comparison_ground_120fps.translateY", 0.0)


def generate() -> Path:
    """Create and save the 120 FPS validation scene."""
    ASSET_PATH.parent.mkdir(parents=True, exist_ok=True)
    cmds.file(new=True, force=True)
    source = _create_skeleton("source", scale=1.0, offset_x=-35.0)
    _create_skeleton("target", scale=0.62, offset_x=35.0, compact_target=True)
    _animate_source(source)
    _add_ground()
    cmds.currentUnit(time=TIME_UNIT)
    cmds.playbackOptions(
        min=FRAME_START,
        max=FRAME_END,
        animationStartTime=FRAME_START,
        animationEndTime=FRAME_END,
    )
    cmds.currentTime(FRAME_START, edit=True)
    cmds.file(rename=str(ASSET_PATH))
    cmds.file(save=True, type="mayaAscii")
    return ASSET_PATH


if __name__ == "__main__":
    maya.standalone.initialize(name="python")
    try:
        path = generate()
        print("V1_120FPS_ASSET|{}|{} bytes".format(path, path.stat().st_size))
    finally:
        maya.standalone.uninitialize()
