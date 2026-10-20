"""Run explicitly with mayapy; excluded from the default core test suite.

The Maya standalone session and temporary directory redirection are provided by
``tests/maya/conftest.py``, so module-level ``maya.cmds`` calls are safe here.
"""

from pathlib import Path

import maya.cmds as cmds


DEMO_SCENE = Path(__file__).resolve().parents[2] / "assets" / "demo_scene.ma"


def test_demo_scene_contains_two_minimal_skeletons() -> None:
    cmds.file(str(DEMO_SCENE), open=True, force=True)

    assert cmds.objExists("source:hips")
    assert cmds.objExists("target:hips")
    assert len(cmds.ls("source:*", type="joint")) >= 8
    assert len(cmds.ls("target:*", type="joint")) >= 8
