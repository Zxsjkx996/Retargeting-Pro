"""Smoke-test the approved Maya 2026 runtime without opening the Maya UI.

Run it with either interpreter; when it is not already running under ``mayapy`` the script
re-launches itself through ``mayapy`` so that Maya's scratch directories stay inside the
repository. See ``tools/maya_env.py`` for why the redirection cannot happen in-process.

    python tools/maya_environment_test.py
    & "D:\\AllSoftWare\\Maya2026\\Maya2026\\bin\\mayapy.exe" tools/maya_environment_test.py

Success prints a line containing ``RETARGET_PRO_ENV_OK``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))

from maya_env import (
    build_maya_environment,
    cleanup_maya_scratch,
    find_mayapy,
    is_redirected,
    redirect_current_process,
)


SUCCESS_MARKER = "RETARGET_PRO_ENV_OK"


def probe_script_job(cmds: object) -> str:
    """Report whether Maya exposes usable scriptJob listing in this runtime."""
    script_job = getattr(cmds, "scriptJob", None)
    if not callable(script_job):
        return "missing"
    try:
        jobs = script_job(listJobs=True)
    except Exception as exc:  # Maya reports capability failures as runtime-specific exceptions.
        return "error:{}".format(type(exc).__name__)
    if jobs is None:
        return "standalone-unavailable"
    return "available"


def relaunch_under_mayapy() -> int | None:
    """Run this script with mayapy when the current process did not inherit the redirection."""
    if is_redirected():
        return None

    mayapy = find_mayapy()
    if not mayapy:
        print("mayapy not found; run this script with mayapy explicitly.", file=sys.stderr)
        return 2

    cleanup_maya_scratch()
    environment = build_maya_environment()
    completed = subprocess.run(
        [str(mayapy), str(Path(__file__).resolve())],
        env=environment,
        check=False,
    )
    cleanup_maya_scratch()
    return completed.returncode


def main() -> int:
    redirect_current_process()

    import maya.standalone

    maya.standalone.initialize(name="python")
    try:
        import maya.cmds as cmds

        try:
            from PySide6 import QtCore

            qt_binding = "PySide6"
        except ImportError:
            from PySide2 import QtCore  # type: ignore[no-redef]

            qt_binding = "PySide2"

        if cmds.about(version=True) != "2026":
            raise RuntimeError("Expected Maya 2026")

        if not is_redirected():
            raise RuntimeError("Maya scratch directories are not redirected into the repository")

        if not cmds.pluginInfo("fbxmaya", query=True, loaded=True):
            cmds.loadPlugin("fbxmaya", quiet=True)

        if not cmds.pluginInfo("fbxmaya", query=True, loaded=True):
            raise RuntimeError("fbxmaya plugin did not load")

        script_job_status = probe_script_job(cmds)
        print(
            "{}|maya={}|python={}.{}|qt={}|qtBinding={}|fbx=loaded|scriptJob={}".format(
                SUCCESS_MARKER,
                cmds.about(version=True),
                sys.version_info.major,
                sys.version_info.minor,
                QtCore.qVersion(),
                qt_binding,
                script_job_status,
            )
        )
        return 0
    finally:
        maya.standalone.uninitialize()


if __name__ == "__main__":
    relaunched = relaunch_under_mayapy()
    if relaunched is not None:
        raise SystemExit(relaunched)
    raise SystemExit(main())
