"""Pure integer reference-frame and animation-range resolution."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

from .types import Diagnostic


PLAYBACK_MODE = "playback"
SLIDER_MODE = "slider"
MANUAL_MODE = "manual"
_VALID_MODES = {PLAYBACK_MODE, SLIDER_MODE, MANUAL_MODE}


class TimeRangeError(ValueError):
    """Raised when a reference frame or animation range is invalid."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


@dataclass(frozen=True)
class FrameResolution:
    """An integer frame plus an optional centralized rounding warning."""

    frame: int
    warning: Diagnostic | None = None


@dataclass(frozen=True)
class AnimationRange:
    """Inclusive integer frame range selected by one of the V1 modes."""

    mode: str
    start_frame: int
    end_frame: int
    warnings: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if self.mode not in _VALID_MODES:
            raise ValueError("mode must be playback, slider, or manual")
        if self.start_frame > self.end_frame:
            raise ValueError("start_frame must not be greater than end_frame")

    @property
    def frame_count(self) -> int:
        """Return the inclusive number of integer frames."""
        return self.end_frame - self.start_frame + 1

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible range description."""
        return {
            "mode": self.mode,
            "start_frame": self.start_frame,
            "end_frame": self.end_frame,
            "frame_count": self.frame_count,
            "warnings": [warning.to_dict() for warning in self.warnings],
        }


def _round_frame(value: float | int, label: str) -> FrameResolution:
    detail_value: object = value
    if not isinstance(value, (int, float, str, bool)):
        detail_value = repr(value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TimeRangeError(
            Diagnostic.blocking(
                "INVALID_FRAME_VALUE",
                "Frame value must be a finite number.",
                {"label": label, "value": detail_value},
            )
        )
    numeric = float(value)
    if not math.isfinite(numeric):
        raise TimeRangeError(
            Diagnostic.blocking(
                "INVALID_FRAME_VALUE",
                "Frame value must be a finite number.",
                {"label": label, "value": repr(value)},
            )
        )
    rounded = math.floor(numeric + 0.5) if numeric >= 0.0 else math.ceil(numeric - 0.5)
    if numeric == rounded:
        return FrameResolution(int(rounded))
    return FrameResolution(
        int(rounded),
        Diagnostic.warning(
            "NON_INTEGER_FRAME_ROUNDED",
            "Non-integer frame was rounded to the nearest integer frame.",
            {"label": label, "input": numeric, "rounded": int(rounded)},
        ),
    )


def resolve_reference_frame(value: float | int, label: str = "reference_frame") -> FrameResolution:
    """Round one reference frame and return at most one warning."""
    return _round_frame(value, label)


def _resolve_pair(values: Sequence[float | int], label: str) -> tuple[int, int, tuple[Diagnostic, ...]]:
    if isinstance(values, (str, bytes)) or len(values) != 2:
        raise TimeRangeError(
            Diagnostic.blocking(
                "INVALID_FRAME_RANGE",
                "Frame range must contain exactly two values.",
                {"label": label},
            )
        )
    start = _round_frame(values[0], label + ".start")
    end = _round_frame(values[1], label + ".end")
    if start.frame > end.frame:
        raise TimeRangeError(
            Diagnostic.blocking(
                "INVALID_FRAME_RANGE",
                "Animation range start must not be greater than end.",
                {"start_frame": start.frame, "end_frame": end.frame},
            )
        )
    warnings = tuple(item for item in (start.warning, end.warning) if item is not None)
    return start.frame, end.frame, warnings


def resolve_animation_range(
    mode: str,
    playback_range: Sequence[float | int],
    slider_range: Sequence[float | int] | None = None,
    manual_start: float | int | None = None,
    manual_end: float | int | None = None,
) -> AnimationRange:
    """Resolve playback, visible-slider, or manual inputs to an inclusive range."""
    if mode not in _VALID_MODES:
        raise TimeRangeError(
            Diagnostic.blocking(
                "INVALID_RANGE_MODE",
                "Animation range mode is not supported.",
                {"mode": mode, "supported_modes": sorted(_VALID_MODES)},
            )
        )
    if mode == PLAYBACK_MODE:
        values = playback_range
        label = "playback_range"
    elif mode == SLIDER_MODE:
        if slider_range is None:
            raise TimeRangeError(
                Diagnostic.blocking(
                    "MISSING_SLIDER_RANGE",
                    "Slider mode requires a visible time-slider range.",
                )
            )
        values = slider_range
        label = "slider_range"
    else:
        if manual_start is None or manual_end is None:
            raise TimeRangeError(
                Diagnostic.blocking(
                    "MISSING_MANUAL_RANGE",
                    "Manual mode requires both start and end frames.",
                )
            )
        values = (manual_start, manual_end)
        label = "manual_range"
    start, end, warnings = _resolve_pair(values, label)
    return AnimationRange(mode, start, end, warnings)
