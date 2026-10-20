"""Sample the internal long demo asset for the V1-12A Root-only spike."""

from pathlib import Path

import maya.cmds as cmds

from tools.root_grounding_spike import analyze_scenario


LONG_DEMO_SCENE = Path(__file__).resolve().parents[2] / "assets" / "mvp_long_demo_scene.ma"


def test_internal_long_demo_asset_produces_repeatable_grounding_metrics() -> None:
    cmds.file(str(LONG_DEMO_SCENE), open=True, force=True)
    original_time = float(cmds.currentTime(query=True))
    try:
        samples = []
        for frame in range(1, 121):
            cmds.currentTime(frame, edit=True)
            left = cmds.xform(
                "source:left_foot",
                query=True,
                worldSpace=True,
                translation=True,
            )
            right = cmds.xform(
                "source:right_foot",
                query=True,
                worldSpace=True,
                translation=True,
            )
            samples.append(
                {
                    "frame": frame,
                    "left_y": float(left[1]),
                    "right_y": float(right[1]),
                }
            )
        all_y = [item["left_y"] for item in samples] + [item["right_y"] for item in samples]
        print("ROOT_GROUNDING_INPUT|min_y={:.6f}|max_y={:.6f}".format(min(all_y), max(all_y)))
        report = analyze_scenario(
            {"name": "mvp_long_demo_scene", "frames": samples},
            ground_y=min(all_y),
            speed_threshold=0.5,
            min_duration=3,
            conflict_threshold=1.0,
        )
    finally:
        cmds.currentTime(original_time, edit=True)

    print(
        "ROOT_GROUNDING_SPIKE|asset=mvp_long_demo_scene|frames={}|penetration_frames={}"
        "|support_frames={}|support_switches={}|max_support_residual={:.6f}"
        "|max_correction_jump={:.6f}".format(
            report["frame_count"],
            report["penetration_frames"],
            report["support_frames"],
            report["support_switches"],
            report["max_stable_support_residual"],
            report["max_root_correction_jump"],
        )
    )
    assert report["frame_count"] == 120
    assert report["penetration_frames"] == 0
    assert report["support_frames"] > 0
