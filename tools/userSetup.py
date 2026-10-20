"""Retarget Pro Maya 2026 startup configuration."""

import sys

from maya import cmds, utils


PROJECT_ROOT = r"D:/Appdata/PythonProjects/MayaScripts"
COMMAND_PORT = "127.0.0.1:7002"


if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def _start_retarget_pro_port() -> None:
    """Open the local Python command port after Maya finishes starting."""
    try:
        if not cmds.commandPort(COMMAND_PORT, query=True):
            cmds.commandPort(
                name=COMMAND_PORT,
                sourceType="python",
                echoOutput=True,
            )
            print("Retarget Pro Python commandPort ready: 7002")
    except RuntimeError as exc:
        print("Retarget Pro commandPort setup skipped: {}".format(exc))


utils.executeDeferred(_start_retarget_pro_port)

