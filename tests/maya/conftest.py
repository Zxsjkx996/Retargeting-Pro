"""Shared Maya session setup for integration tests.

Run these tests through the repository runner so Maya's scratch directories stay out of the user
profile **before the interpreter starts**:

    python tools/run_maya_tests.py
    python tools/run_maya_tests.py tests/maya/test_maya_smoke.py

Running ``mayapy -m pytest tests/maya`` directly also works; this file then applies the same
redirection in-process and additionally guards the live scene.

Responsibilities:

1. Apply the repository temp redirection shared with ``tools/maya_env.py``.
2. Initialize ``maya.standalone`` before pytest imports any test module. Under a bare ``mayapy``
   run, ``maya.cmds`` is an uninitialized stub whose attributes raise ``AttributeError``, so
   module-level ``cmds`` calls in test files fail without this hook.
3. Keep the default ``tmp_path`` / ``tmp_path_factory`` fixtures on the path pytest resolved before
   this hook ran, so test scratch directories are still cleaned up automatically.

Test modules must not call ``maya.standalone.initialize()`` themselves; see ``docs/DECISIONS.md``
DEC-05.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROJECT_TEMP = PROJECT_ROOT / "tmp"

# The redirect helpers are shared with tools/maya_environment_test.py and tools/run_maya_tests.py.
if str(PROJECT_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "tools"))

from maya_env import is_redirected, redirect_current_process  # noqa: E402


def pytest_configure(config: pytest.Config) -> None:
    """Initialize a Maya standalone session before test modules are imported."""
    import maya.cmds as cmds

    if hasattr(cmds, "about"):
        # Already inside an initialized Maya session; never initialize twice.
        return

    redirect_current_process()

    if not is_redirected():
        raise RuntimeError("Maya scratch directories are not redirected into the repository")

    config._retarget_pro_temp_redirected = True  # type: ignore[attr-defined]

    import maya.standalone

    maya.standalone.initialize(name="python")

    config._retarget_pro_standalone_started = True  # type: ignore[attr-defined]


def pytest_unconfigure(config: pytest.Config) -> None:
    """Shut the standalone session down and remove the scratch directories it created."""
    if not getattr(config, "_retarget_pro_standalone_started", False):
        return

    import maya.standalone

    maya.standalone.uninitialize()

    shutil.rmtree(PROJECT_TEMP / "maya", ignore_errors=True)
    shutil.rmtree(PROJECT_TEMP / "localappdata", ignore_errors=True)


@pytest.fixture(autouse=True)
def protect_live_scene() -> Iterator[None]:
    """Refuse to run integration tests against a scene the user opened by hand.

    A standalone session always starts with an untitled, unsaved scene. If that is not the case,
    the tests were pointed at real user work and must not modify it.
    """
    import maya.cmds as cmds

    scene = cmds.file(query=True, sceneName=True)
    if scene:
        pytest.fail(
            "Refusing to run Maya integration tests on a saved scene: {}. "
            "Use maya.standalone instead of a live Maya session.".format(scene)
        )
    yield
    cmds.file(new=True, force=True)
