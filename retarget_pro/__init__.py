"""Public package entry point for Retarget Pro."""

from typing import Any

__version__ = "0.1.0.dev0"

__all__ = ["__version__", "launch", "launch_batch_window"]


def launch() -> Any:
    """Open or raise the Retarget Pro scaffold window inside Maya."""
    from .ui.main_window import launch as launch_window

    return launch_window()


def launch_batch_window() -> Any:
    """Open or raise the presentation-only V2 batch folder window inside Maya."""
    from .ui.batch_window import launch_batch_window as launch_window

    return launch_window()
