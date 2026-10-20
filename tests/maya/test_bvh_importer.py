"""Maya integration tests for BVH hierarchy and motion import."""

from __future__ import annotations

from pathlib import Path

import maya.cmds as cmds
import pytest

from retarget_pro.core.bvh import parse_bvh_text
from retarget_pro.maya_adapter import bvh_importer


BVH_TEXT = """HIERARCHY
ROOT Hips
{
  OFFSET 1 2 3
  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
  JOINT Chest
  {
    OFFSET 0 10 0
    CHANNELS 3 Zrotation Xrotation Yrotation
    End Site
    {
      OFFSET 0 5 0
    }
  }
}
MOTION
Frames: 2
Frame Time: 0.0333333
0 0 0 0 0 0 0 0 0
4 5 6 10 20 30 40 50 60
"""


def test_import_creates_hierarchy_keys_channels_and_restores_scene_state() -> None:
    cmds.currentTime(17, edit=True)
    cmds.currentUnit(time="film")
    result = bvh_importer.import_bvh(parse_bvh_text(BVH_TEXT), namespace="bvh_test")

    assert result.frame_count == 2
    assert result.start_frame == 1
    assert result.end_frame == 2
    assert len(result.joints) == 2
    assert cmds.currentTime(query=True) == pytest.approx(17.0)
    assert cmds.currentUnit(query=True, time=True) == "film"
    assert cmds.listRelatives(result.root_joint, children=True, type="joint", fullPath=True)

    root = result.root_joint
    child = cmds.listRelatives(root, children=True, type="joint", fullPath=True)[0]
    assert cmds.getAttr("{}.translateX".format(root), time=2) == pytest.approx(5.0)
    assert cmds.getAttr("{}.translateY".format(root), time=2) == pytest.approx(7.0)
    assert cmds.getAttr("{}.translateZ".format(root), time=2) == pytest.approx(9.0)
    assert cmds.getAttr("{}.rotateZ".format(root), time=2) == pytest.approx(10.0)
    assert cmds.getAttr("{}.rotateX".format(root), time=2) == pytest.approx(20.0)
    assert cmds.getAttr("{}.rotateY".format(root), time=2) == pytest.approx(30.0)
    assert cmds.getAttr("{}.rotateZ".format(child), time=2) == pytest.approx(40.0)
    assert cmds.getAttr("{}.rotateX".format(child), time=2) == pytest.approx(50.0)
    assert cmds.getAttr("{}.rotateY".format(child), time=2) == pytest.approx(60.0)
    assert cmds.keyframe(root, query=True, attribute="translateX", timeChange=True) == [1.0, 2.0]
    assert cmds.keyframe(child, query=True, attribute="rotateZ", timeChange=True) == [1.0, 2.0]


def test_import_from_path_and_failure_cleanup_restore_time(tmp_path: Path) -> None:
    path = tmp_path / "sample.bvh"
    path.write_text(BVH_TEXT, encoding="utf-8")
    cmds.currentTime(23, edit=True)

    result = bvh_importer.import_bvh(path, start_frame=10)
    assert result.start_frame == 10
    assert result.end_frame == 11
    assert cmds.currentTime(query=True) == pytest.approx(23.0)

    bad_path = tmp_path / "bad.bvh"
    bad_path.write_text(BVH_TEXT.replace("Frames: 2", "Frames: nope"), encoding="utf-8")
    with pytest.raises(bvh_importer.BvhImportError) as error:
        bvh_importer.import_bvh(bad_path)
    assert error.value.diagnostic.code == "BVH_FIELD_INVALID"
    assert cmds.currentTime(query=True) == pytest.approx(23.0)


def test_invalid_start_frame_is_blocking() -> None:
    with pytest.raises(bvh_importer.BvhImportError) as error:
        bvh_importer.import_bvh(parse_bvh_text(BVH_TEXT), start_frame=1.5)
    assert error.value.diagnostic.code == "BVH_INVALID_START_FRAME"

