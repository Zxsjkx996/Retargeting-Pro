"""Shared Maya process environment for the development and test tools.

Maya writes its session log and preference folders while the interpreter starts, which is earlier
than any Python-level hook can run. Any tool that must keep those writes inside the repository has
to therefore set the environment variables on the mayapy **child process**, not from within the
running interpreter.

Both ``tools/maya_environment_test.py`` and ``tools/run_maya_tests.py`` consume this module.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROJECT_TEMP = PROJECT_ROOT / "tmp"

# Explicit marker so that "has this process been redirected?" is a fact, not an inference from
# TEMP, which any user or tool could legitimately point somewhere else.
REDIRECT_MARKER = "RETARGET_PRO_MAYA_TEMP_ROOT"
MAYA_SESSION_LOG_PATTERN = "MayaCLM-*.log"
MAYA_SCRATCH_DIRECTORIES = ("maya", "localappdata")

MAYAPY_CANDIDATES = (
    Path(r"D:\AllSoftWare\Maya2026\Maya2026\bin\mayapy.exe"),
    Path(r"C:\Program Files\Autodesk\Maya2026\bin\mayapy.exe"),
)


def find_mayapy() -> Path:
    """Return the mayapy executable, preferring the documented development path."""
    for candidate in MAYAPY_CANDIDATES:
        if candidate.is_file():
            return candidate
    return Path()


def build_maya_environment(base: dict[str, str] | None = None) -> dict[str, str]:
    """Clone an environment with Maya writes redirected to the repository temp folder."""
    environment = dict(os.environ if base is None else base)
    environment["TEMP"] = str(PROJECT_TEMP)
    environment["TMP"] = str(PROJECT_TEMP)
    environment["MAYA_APP_DIR"] = str(PROJECT_TEMP / "maya")
    environment["LOCALAPPDATA"] = str(PROJECT_TEMP / "localappdata")
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["MAYA_DISABLE_CER"] = "1"
    environment["MAYA_DISABLE_CIP"] = "1"
    environment[REDIRECT_MARKER] = str(PROJECT_TEMP)
    return environment


def cleanup_maya_scratch() -> list[Path]:
    """Remove repository-scoped Maya logs and scratch directories after a child exits."""
    removed_logs: list[Path] = []
    for log_path in PROJECT_TEMP.glob(MAYA_SESSION_LOG_PATTERN):
        log_path.unlink()
        removed_logs.append(log_path)

    for directory_name in MAYA_SCRATCH_DIRECTORIES:
        directory = PROJECT_TEMP / directory_name
        if directory.exists():
            shutil.rmtree(directory)

    return removed_logs


def redirect_current_process() -> None:
    """Apply the same redirection inside an already running Maya process.

    ``TEMP`` and ``TMP`` are read by Maya when it opens the session log, which happens during
    ``maya.standalone.initialize``. Setting them before that call therefore also keeps the log
    inside the repository; anything Maya opened even earlier cannot be moved.
    """
    PROJECT_TEMP.mkdir(parents=True, exist_ok=True)
    os.environ.update(build_maya_environment())


def is_redirected() -> bool:
    """Report whether this process already points Maya's writable directories at the repository."""
    return os.environ.get(REDIRECT_MARKER) == str(PROJECT_TEMP)
