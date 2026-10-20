"""Read Maya time values and delegate range semantics to the pure core."""

from __future__ import annotations

from typing import Sequence

import maya.cmds as cmds

from retarget_pro.core.time_range import (
    AnimationRange,
    FrameResolution,
    resolve_animation_range,
    resolve_reference_frame,
)


def read_current_frame() -> float:
    """Return Maya's current time without changing the scene."""
    return float(cmds.currentTime(query=True))


def read_playback_range() -> tuple[float, float]:
    """Return Maya's animation start/end range."""
    return (
        float(cmds.playbackOptions(query=True, animationStartTime=True)),
        float(cmds.playbackOptions(query=True, animationEndTime=True)),
    )


def read_time_slider_range() -> tuple[float, float]:
    """Return the visible time-slider range defined by Maya's min/max values."""
    return (
        float(cmds.playbackOptions(query=True, minTime=True)),
        float(cmds.playbackOptions(query=True, maxTime=True)),
    )


def resolve_current_reference_frame(label: str = "current_frame") -> FrameResolution:
    """Round Maya's current frame according to DEC-03."""
    return resolve_reference_frame(read_current_frame(), label)


def resolve_scene_animation_range(
    mode: str,
    slider_range: Sequence[float | int] | None = None,
    manual_start: float | int | None = None,
    manual_end: float | int | None = None,
) -> AnimationRange:
    """Read Maya ranges and resolve them with the core's deterministic rules."""
    return resolve_animation_range(
        mode,
        playback_range=read_playback_range(),
        slider_range=slider_range if slider_range is not None else read_time_slider_range(),
        manual_start=manual_start,
        manual_end=manual_end,
    )
