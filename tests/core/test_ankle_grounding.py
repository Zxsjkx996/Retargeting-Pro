import pytest

from retarget_pro.core import ankle_grounding
from retarget_pro.core.types import CacheFrame, FrameTransform, RetargetCache
from retarget_pro.core.grounding import GroundingFrameResult, GroundingResult


def _cache(frame_numbers=(1, 2, 3)) -> RetargetCache:
    return RetargetCache(
        frames=tuple(
            CacheFrame(
                frame,
                (
                    FrameTransform("left_ankle", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
                    FrameTransform("right_ankle", (0.2, 0.0, 0.0), (0.0, 1.0, 0.0)),
                    FrameTransform("hips", (0.0, 0.0, 0.0), (0.0, 2.0, 0.0)),
                ),
            )
            for frame in frame_numbers
        )
    )


def _grounding(residuals=(0.1, 0.1, 0.1), stable=("left_foot",)) -> GroundingResult:
    return GroundingResult(
        ground_y=0.0,
        frames=tuple(
            GroundingFrameResult(
                frame=index,
                root_translation=(0.0, 2.0, 0.0),
                correction=0.0,
                stable_feet=stable,
                support_foot="left_foot",
                residuals={"left_foot": value, "right_foot": 0.0},
                penetration=False,
            )
            for index, value in enumerate(residuals, 1)
        ),
    )


def _vectors(frame_numbers=(1, 2, 3)) -> dict[int, dict[str, tuple[float, float, float]]]:
    return {
        frame: {"left_foot": (0.0, 0.0, 1.0), "right_foot": (0.0, 0.0, 1.0)}
        for frame in frame_numbers
    }


def test_disabled_compensation_returns_v1_cache_unchanged() -> None:
    cache = _cache()
    result = ankle_grounding.compensate_ankle_rotation(
        cache,
        _grounding(),
        {"left_foot": "left_ankle", "right_foot": "right_ankle"},
        _vectors(),
        config=ankle_grounding.AnkleGroundingConfig(enabled=False),
    )

    assert result.cache.to_dict() == cache.to_dict()
    assert all(not any(value for value in frame.corrections.values()) for frame in result.frames)
    assert result.diagnostics == ()


def test_enabled_compensation_reduces_hover_without_moving_root_or_other_joints() -> None:
    cache = _cache()
    result = ankle_grounding.compensate_ankle_rotation(
        cache,
        _grounding(),
        {"left_foot": "left_ankle", "right_foot": "right_ankle"},
        _vectors(),
        config=ankle_grounding.AnkleGroundingConfig(enabled=True),
    )

    first = result.frames[0]
    assert first.corrections["left_foot"] == pytest.approx(0.1)
    assert first.residuals_after["left_foot"] == pytest.approx(0.0)
    assert first.rotations["left_foot"][0] == pytest.approx(0.1)
    assert result.cache.frames[0].transforms[2].translation == (0.0, 2.0, 0.0)
    assert result.cache.frames[0].transforms[1].rotation == (0.2, 0.0, 0.0)


def test_contact_transition_is_smoothed_and_rotation_is_limited() -> None:
    cache = _cache()
    grounding = _grounding(residuals=(0.2, 0.2, 0.2), stable=())
    grounding = GroundingResult(
        ground_y=0.0,
        frames=tuple(
            GroundingFrameResult(
                frame=index,
                root_translation=(0.0, 2.0, 0.0),
                correction=0.0,
                stable_feet=("left_foot",) if index == 2 else (),
                support_foot="left_foot" if index == 2 else None,
                residuals={"left_foot": 0.2, "right_foot": 0.0},
                penetration=False,
            )
            for index in (1, 2, 3)
        ),
    )
    result = ankle_grounding.compensate_ankle_rotation(
        cache,
        grounding,
        {"left_foot": "left_ankle", "right_foot": "right_ankle"},
        _vectors(),
        config=ankle_grounding.AnkleGroundingConfig(
            enabled=True,
            max_rotation_radians=0.05,
            smoothing_window=3,
        ),
    )

    assert result.frames[0].corrections["left_foot"] == pytest.approx(0.025)
    assert result.frames[1].corrections["left_foot"] == pytest.approx(0.0166667, abs=1e-7)
    assert all(frame.residuals_after["left_foot"] >= 0.0 for frame in result.frames)
    assert any(item.code == "ANKLE_ROTATION_LIMIT_REACHED" for item in result.diagnostics)


def test_missing_vector_and_small_lever_arm_are_reported_without_penetration() -> None:
    cache = _cache()
    vectors = {1: {"left_foot": (0.0, 0.0, 0.0)}}
    result = ankle_grounding.compensate_ankle_rotation(
        cache,
        _grounding(),
        {"left_foot": "left_ankle", "right_foot": "right_ankle"},
        vectors,
        config=ankle_grounding.AnkleGroundingConfig(enabled=True),
    )

    codes = {item.code for item in result.diagnostics}
    assert "ANKLE_FOOT_VECTOR_MISSING" in codes
    assert "ANKLE_LEVER_ARM_TOO_SMALL" in codes
    assert all(
        residual >= 0.0
        for frame in result.frames
        for residual in frame.residuals_after.values()
    )
