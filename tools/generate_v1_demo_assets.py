"""Generate local, dependency-free V1 demo Maya scenes.

Run with Maya's Python interpreter:

    mayapy tools/generate_v1_demo_assets.py

The scenes contain only procedurally created joints, animation curves, and a ground plane.  They
are intended for local V1 manual validation and are not third-party assets.
"""

from __future__ import annotations

import sys
from pathlib import Path

import maya.cmds as cmds
import maya.standalone


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = PROJECT_ROOT / "assets"


def _joint(name: str, position: tuple[float, float, float], parent: str | None = None) -> str:
    cmds.select(parent, replace=True) if parent else cmds.select(clear=True)
    return cmds.joint(name=name, position=position)


def _create_skeleton(
    namespace: str,
    *,
    scale: float,
    offset_x: float,
    broken_mapping: bool = False,
) -> dict[str, str]:
    cmds.namespace(add=namespace)
    cmds.namespace(setNamespace=namespace)
    x = offset_x
    joints: dict[str, str] = {}

    def add(role: str, position: tuple[float, float, float], parent: str | None = None) -> str:
        name = role
        if broken_mapping and role == "left_lower_leg":
            name = "left_mystery_segment"
        node = _joint(name, tuple(x + value for value in position), parent)
        joints[role] = node
        return node

    hips = add("hips", (0.0, 10.0 * scale, 0.0))
    spine = add("spine", (0.0, 14.0 * scale, 0.0), hips)
    chest = add("chest", (0.0, 18.0 * scale, 0.0), spine)
    neck = add("neck", (0.0, 21.0 * scale, 0.0), chest)
    add("head", (0.0, 24.0 * scale, 0.0), neck)

    for side, sign in (("left", 1.0), ("right", -1.0)):
        clavicle = add("{}_clavicle".format(side), (2.0 * sign * scale, 19.0 * scale, 0.0), chest)
        upper_arm = add(
            "{}_upper_arm".format(side),
            (5.0 * sign * scale, 19.0 * scale, 0.0),
            clavicle,
        )
        lower_arm = add(
            "{}_lower_arm".format(side),
            (8.0 * sign * scale, 18.0 * scale, 0.0),
            upper_arm,
        )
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
        add("{}_toe".format(side), (2.5 * sign * scale, 0.5 * scale, 2.2 * scale), foot)

    cmds.namespace(setNamespace=":")
    return joints


def _key(node: str, attribute: str, frame: int, value: float) -> None:
    cmds.setKeyframe(node, attribute=attribute, time=frame, value=value)


def _animate_source(joints: dict[str, str]) -> None:
    for frame in range(1, 361, 12):
        if frame <= 120:
            phase = (frame - 1) / 119.0
            z = 24.0 * phase
            swing = 28.0
        elif frame <= 240:
            phase = (frame - 121) / 119.0
            z = 24.0 + 48.0 * phase
            swing = 48.0
        else:
            z = 72.0
            swing = 10.0
        _key(joints["hips"], "translateZ", frame, z)
        _key(joints["hips"], "translateY", frame, 10.0 + (0.5 if frame % 24 == 12 else 0.0))
        _key(joints["hips"], "rotateY", frame, 4.0 * (1.0 if frame % 24 < 12 else -1.0))
        for side, sign in (("left", 1.0), ("right", -1.0)):
            opposite = -sign
            leg_value = swing * (1.0 if frame % 24 < 12 else -1.0) * sign
            arm_value = swing * (1.0 if frame % 24 < 12 else -1.0) * opposite
            _key(joints["{}_upper_leg".format(side)], "rotateX", frame, leg_value)
            _key(joints["{}_lower_leg".format(side)], "rotateX", frame, -abs(leg_value) * 0.55)
            _key(joints["{}_upper_arm".format(side)], "rotateZ", frame, arm_value)
            _key(joints["{}_lower_arm".format(side)], "rotateZ", frame, arm_value * 0.35)
        if frame >= 241:
            wave = 55.0 if frame % 24 < 12 else -35.0
            _key(joints["right_upper_arm"], "rotateZ", frame, wave)
            _key(joints["right_lower_arm"], "rotateZ", frame, -wave * 0.5)
            _key(joints["right_hand"], "rotateY", frame, wave * 0.25)

    cmds.keyTangent(list(joints.values()), inTangentType="linear", outTangentType="linear")


def _add_ground() -> None:
    cmds.polyPlane(
        name="comparison_ground",
        width=180.0,
        height=180.0,
        subdivisionsX=1,
        subdivisionsY=1,
    )
    cmds.setAttr("comparison_ground.translateY", 0.0)
    cmds.setAttr("comparison_ground.visibility", True)


def _save_scene(path: Path, broken_mapping: bool = False) -> None:
    cmds.file(new=True, force=True)
    source = _create_skeleton("source", scale=1.0, offset_x=-18.0)
    _create_skeleton("target", scale=0.68, offset_x=18.0, broken_mapping=broken_mapping)
    _animate_source(source)
    _add_ground()
    cmds.playbackOptions(min=1, max=360, animationStartTime=1, animationEndTime=360)
    cmds.currentTime(1, edit=True)
    cmds.file(rename=str(path))
    cmds.file(save=True, type="mayaAscii")


def generate() -> tuple[Path, Path]:
    """Generate and save the normal/Q and intentionally broken mapping scenes."""
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    normal = ASSET_DIR / "v1_demo_scene.ma"
    broken = ASSET_DIR / "v1_mapping_error_scene.ma"
    _save_scene(normal)
    _save_scene(broken, broken_mapping=True)
    return normal, broken


if __name__ == "__main__":
    maya.standalone.initialize(name="python")
    try:
        generated = generate()
        for path in generated:
            print("V1_DEMO_ASSET|{}|{} bytes".format(path, path.stat().st_size))
    finally:
        maya.standalone.uninitialize()
