"""Maya integration coverage for raw current-time and range reads."""

import maya.cmds as cmds

from retarget_pro.maya_adapter import time_range


def test_maya_time_reads_feed_core_range_resolution() -> None:
    cmds.file(new=True, force=True)
    cmds.playbackOptions(
        animationStartTime=1.0,
        animationEndTime=24.0,
        minTime=4.0,
        maxTime=18.0,
    )
    cmds.currentTime(12.6, edit=True)

    current = time_range.resolve_current_reference_frame()
    playback = time_range.resolve_scene_animation_range("playback")
    slider = time_range.resolve_scene_animation_range("slider")

    assert current.frame == 13
    assert current.warning is not None
    assert (playback.start_frame, playback.end_frame) == (1, 24)
    assert (slider.start_frame, slider.end_frame) == (4, 18)
    assert cmds.currentTime(query=True) == 12.6
