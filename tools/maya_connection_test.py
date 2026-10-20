"""Verify Python execution in a running Maya instance through commandPort."""

from __future__ import annotations

import argparse
import socket


HOST = "127.0.0.1"
PORT = 7002
SUCCESS_MARKER = "RETARGET_PRO_MAYA_OK"


READ_ONLY_CODE = """
import maya.cmds as cmds
print("RETARGET_PRO_MAYA_OK|version={}|scene={}".format(
    cmds.about(version=True),
    cmds.file(query=True, sceneName=True) or "untitled",
))
""".strip()


VISIBLE_TEST_CODE = """
import maya.cmds as cmds

node = "RetargetPro_ConnectionTest"
if cmds.objExists(node):
    cmds.delete(node)

transform, _shape = cmds.polyCube(name=node)
cmds.setAttr(transform + ".translateX", 2.0)
cmds.select(transform, replace=True)
cmds.warning("Retarget Pro connection OK: " + transform)
print("RETARGET_PRO_MAYA_OK|created=" + transform)
""".strip()


UI_TEST_CODE = """
import importlib
import retarget_pro
import retarget_pro.ui.main_window as main_window

main_window = importlib.reload(main_window)
window = main_window.launch()
print("RETARGET_PRO_MAYA_OK|window={}|calculate_enabled={}|preview_enabled={}".format(
    window.windowTitle(),
    window.calculate_button.isEnabled(),
    window.preview_button.isEnabled(),
))
""".strip()


UI_LIFECYCLE_TEST_CODE = """
import importlib
try:
    from PySide6 import QtCore, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtWidgets
import maya.cmds as cmds
import retarget_pro.ui.main_window as main_window

main_window = importlib.reload(main_window)
for widget in list(QtWidgets.QApplication.topLevelWidgets()):
    if widget.objectName() == main_window.WINDOW_OBJECT_NAME:
        widget.close()
QtWidgets.QApplication.processEvents()
QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)

first = main_window.launch()
main_window = importlib.reload(main_window)
second = main_window.launch()
if first is not second:
    raise RuntimeError("Repeated launch did not reuse the existing window")
if len(main_window._find_existing_windows()) != 1:
    raise RuntimeError("Repeated launch left duplicate Retarget Pro windows")

job_id = cmds.scriptJob(event=("SelectionChanged", lambda: None), protected=True)
if not isinstance(job_id, int) or job_id <= 0:
    raise RuntimeError("Maya did not create the lifecycle probe scriptJob")
first.register_script_job(job_id)
first.close()
QtWidgets.QApplication.processEvents()
QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
if cmds.scriptJob(exists=job_id):
    raise RuntimeError("Window close leaked its registered scriptJob")
if main_window._WINDOW is not None:
    raise RuntimeError("Window close left the singleton reference alive")

third = main_window.launch()
if not third.isVisible():
    raise RuntimeError("Window did not reopen after close")
third.close()
QtWidgets.QApplication.processEvents()
QtWidgets.QApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
if main_window._find_existing_windows():
    raise RuntimeError("Window close left a top-level Qt object behind")
print("RETARGET_PRO_MAYA_OK|lifecycle=passed")
""".strip()


def send_python(code: str, host: str = HOST, port: int = PORT) -> str:
    payload = "exec({!r})\n".format(code).encode("utf-8")
    chunks: list[bytes] = []

    with socket.create_connection((host, port), timeout=5.0) as connection:
        connection.sendall(payload)
        connection.settimeout(1.0)

        while True:
            try:
                chunk = connection.recv(4096)
            except socket.timeout:
                break
            if not chunk:
                break
            chunks.append(chunk)

    return b"".join(chunks).decode("utf-8", errors="replace").rstrip("\x00")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--create-cube",
        action="store_true",
        help="Create and select RetargetPro_ConnectionTest in Maya.",
    )
    actions.add_argument(
        "--launch-ui",
        action="store_true",
        help="Launch the Retarget Pro development window in Maya.",
    )
    actions.add_argument(
        "--ui-lifecycle",
        action="store_true",
        help="Check repeated launch, close cleanup, and reopen in Maya.",
    )
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.ui_lifecycle:
        code = UI_LIFECYCLE_TEST_CODE
    elif args.launch_ui:
        code = UI_TEST_CODE
    elif args.create_cube:
        code = VISIBLE_TEST_CODE
    else:
        code = READ_ONLY_CODE

    try:
        response = send_python(code, host=args.host, port=args.port)
    except (ConnectionRefusedError, TimeoutError, OSError) as exc:
        print("Maya connection failed: {}".format(exc))
        print("Start Maya 2026 and confirm that userSetup.py opened port 7002.")
        return 1

    if SUCCESS_MARKER not in response:
        print("Maya accepted the socket connection but execution was not verified.")
        if response:
            print("Maya response:\n{}".format(response))
        return 2

    marker = next(
        (line.strip("\x00\r ") for line in response.splitlines() if SUCCESS_MARKER in line),
        SUCCESS_MARKER,
    )
    print("Maya Python execution verified.")
    print(marker)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
