import json

import pytest

from retarget_pro.core import curve_simplify
from retarget_pro.core.types import CacheFrame, FrameTransform, RetargetCache


def _cache(points):
    return RetargetCache(
        frames=tuple(
            CacheFrame(
                index + 1,
                (FrameTransform("root", (0.0, 0.0, 0.0), point),),
            )
            for index, point in enumerate(points)
        )
    )


def test_disabled_by_default_preserves_all_keys_and_reports_zero_error() -> None:
    result = curve_simplify.simplify_root_motion(
        _cache([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)]),
        "root",
    )

    assert result.applied is False
    assert result.kept_frames == (1, 2, 3)
    assert result.metrics.simplified_keyframes == 3
    assert result.metrics.max_position_error_cm == pytest.approx(0.0)
    assert result.diagnostics == ()


def test_rdp_reduces_linear_middle_keys_and_keeps_endpoints() -> None:
    result = curve_simplify.simplify_root_motion(
        _cache([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0), (3.0, 0.0, 0.0)]),
        "root",
        config=curve_simplify.SimplificationConfig(enabled=True),
    )

    assert result.applied is True
    assert result.kept_frames == (1, 4)
    assert result.metrics.max_position_error_cm == pytest.approx(0.0)
    assert result.metrics.passed is True


def test_rdp_preserves_translation_and_yaw_spikes_under_baseline_threshold() -> None:
    cache = RetargetCache(
        frames=tuple(
            CacheFrame(
                index,
                (FrameTransform("root", (0.0, yaw, 0.0), (float(index - 1), 0.0, z)),),
            )
            for index, (yaw, z) in enumerate(
                ((0.0, 0.0), (0.0, 0.0), (0.15, 0.4), (0.0, 0.0), (0.0, 0.0)),
                1,
            )
        )
    )
    result = curve_simplify.simplify_root_motion(
        cache,
        "root",
        config=curve_simplify.SimplificationConfig(enabled=True),
    )

    assert 3 in result.kept_frames
    assert result.metrics.max_position_error_cm <= 0.5
    assert result.metrics.max_rotation_error_degrees <= 0.3
    assert result.metrics.p95_position_error_cm <= result.metrics.max_position_error_cm
    json.dumps(result.to_dict(), allow_nan=False)


def test_over_reduction_and_error_failure_fall_back_to_raw_keys() -> None:
    noisy = _cache([(float(index), 0.0, 0.0) for index in range(10)])
    result = curve_simplify.simplify_root_motion(
        noisy,
        "root",
        config=curve_simplify.SimplificationConfig(
            enabled=True,
            position_max_error_cm=0.01,
            position_rms_error_cm=0.01,
            rotation_max_error_degrees=0.01,
            minimum_keyframe_ratio=0.9,
        ),
    )

    assert result.kept_frames == tuple(range(1, 11))
    assert result.applied is False
    assert any(
        item.code in {
            "CURVE_SIMPLIFICATION_OVER_REDUCED",
            "CURVE_SIMPLIFICATION_RETRY_APPLIED",
            "CURVE_SIMPLIFICATION_FALLBACK_RAW",
        }
        for item in result.diagnostics
    )


def test_profiles_lock_sampling_and_threshold_baselines() -> None:
    walk = curve_simplify.SimplificationConfig(profile="walk")
    run = curve_simplify.SimplificationConfig(profile="run")
    in_place = curve_simplify.SimplificationConfig(profile="in_place")

    assert (walk.position_max_error_cm, walk.sample_interval_frames) == (1.0, 2)
    assert (run.position_max_error_cm, run.rotation_max_error_degrees, run.sample_interval_frames) == (
        0.3,
        0.1,
        1,
    )
    assert (in_place.position_max_error_cm, in_place.rotation_max_error_degrees) == (0.05, 0.1)
