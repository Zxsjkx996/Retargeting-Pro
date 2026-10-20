import math

import pytest

from retarget_pro.core.time_range import (
    MANUAL_MODE,
    PLAYBACK_MODE,
    SLIDER_MODE,
    TimeRangeError,
    resolve_animation_range,
    resolve_reference_frame,
)


def test_reference_frames_round_once_with_warning() -> None:
    exact = resolve_reference_frame(12)
    rounded = resolve_reference_frame(12.6, "source_reference")

    assert exact.frame == 12
    assert exact.warning is None
    assert rounded.frame == 13
    assert rounded.warning is not None
    assert rounded.warning.code == "NON_INTEGER_FRAME_ROUNDED"
    assert rounded.warning.details["label"] == "source_reference"


def test_three_range_modes_return_inclusive_integer_ranges() -> None:
    playback = resolve_animation_range(PLAYBACK_MODE, (1.0, 24.0))
    slider = resolve_animation_range(SLIDER_MODE, (1.4, 18.6), slider_range=(4.2, 12.8))
    manual = resolve_animation_range(MANUAL_MODE, (1, 24), manual_start=5.5, manual_end=9.4)

    assert playback.to_dict()["frame_count"] == 24
    assert (slider.start_frame, slider.end_frame) == (4, 13)
    assert len(slider.warnings) == 2
    assert (manual.start_frame, manual.end_frame) == (6, 9)


def test_invalid_ranges_and_non_finite_frames_are_blocking() -> None:
    with pytest.raises(TimeRangeError) as reversed_error:
        resolve_animation_range(MANUAL_MODE, (1, 24), manual_start=24, manual_end=1)
    assert reversed_error.value.diagnostic.code == "INVALID_FRAME_RANGE"

    with pytest.raises(TimeRangeError) as missing_error:
        resolve_animation_range(SLIDER_MODE, (1, 24))
    assert missing_error.value.diagnostic.code == "MISSING_SLIDER_RANGE"

    with pytest.raises(TimeRangeError) as nan_error:
        resolve_reference_frame(math.nan)
    assert nan_error.value.diagnostic.code == "INVALID_FRAME_VALUE"
