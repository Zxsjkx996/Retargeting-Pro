"""Run mayapy test scripts with Maya's scratch directories kept inside the repository.

Why this exists
---------------
Maya writes its session log (``MayaCLM-*.log``) and preference directories while the interpreter
starts, before any pytest plugin or conftest hook runs. In-process redirection therefore cannot
prevent the user profile from being touched, so the environment variables must be set on the
``mayapy`` child process instead. See ``docs/AGENT_WORKFLOW.md`` and ``docs/DECISIONS.md`` DEC-05.

Run this with an ordinary Python interpreter:

    python tools/run_maya_tests.py                  # all tests in tests/maya
    python tools/run_maya_tests.py tests/maya/test_maya_smoke.py
    python tools/run_maya_tests.py -- -k smoke -v   # extra pytest arguments after --

Exit codes match pytest: 0 means every selected test passed.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from maya_env import PROJECT_TEMP, build_maya_environment, cleanup_maya_scratch


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = "tests/maya"
MAYAPY_CANDIDATES = (
    Path(r"D:\AllSoftWare\Maya2026\Maya2026\bin\mayapy.exe"),
    Path(r"C:\Program Files\Autodesk\Maya2026\bin\mayapy.exe"),
)
def find_mayapy() -> Path:
    """Return the mayapy executable, preferring the documented development path."""
    for candidate in MAYAPY_CANDIDATES:
        if candidate.is_file():
            return candidate

    print("mayapy not found. Checked:", file=sys.stderr)
    for candidate in MAYAPY_CANDIDATES:
        print("  {}".format(candidate), file=sys.stderr)
    print("Update MAYAPY_CANDIDATES or docs/environment.md.", file=sys.stderr)
    raise SystemExit(2)


def split_arguments(argv: list[str]) -> tuple[list[str], list[str]]:
    """Split CLI arguments into pytest targets and extra pytest options."""
    if "--" in argv:
        separator = argv.index("--")
        return argv[:separator], argv[separator + 1 :]
    return argv, []


def main(argv: list[str]) -> int:
    mayapy = find_mayapy()
    PROJECT_TEMP.mkdir(parents=True, exist_ok=True)
    cleanup_maya_scratch()

    targets, extra_options = split_arguments(argv)
    if not targets:
        targets = [DEFAULT_TARGET]

    command = [str(mayapy), "-m", "pytest", "--color=no", *targets, *extra_options]
    print("Running: {}".format(" ".join(command)))
    print("Maya scratch directory: {}".format(PROJECT_TEMP))

    completed = subprocess.run(
        command,
        cwd=str(PROJECT_ROOT),
        env=build_maya_environment(),
        check=False,
    )
    removed_logs = cleanup_maya_scratch()

    print("pytest exit code: {}".format(completed.returncode))
    if removed_logs:
        print("Removed Maya session logs: " + ", ".join(path.name for path in removed_logs))
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
