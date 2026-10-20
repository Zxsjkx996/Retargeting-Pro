import pytest

from retarget_pro.core import grounding, math3d
from retarget_pro.core.types import CacheFrame, FrameTransform, RetargetCache


def _frame(
    frame: int,
    left_y: float,
    right_y: float,
    root_y: float = 0.0,
) -> grounding.GroundingFrameInput:
    return grounding.GroundingFrameInput(
        frame=frame,
        root_translation=(0.0, root_y, 0.0),
        foot_positions={
            "left_foot": (0.0, left_y, 0.0),
            "right_foot": (0.0, right_y, 0.0),
        },
    )


def test_ground_height_uses_lowest_reference_foot_and_offset() -> None:
    assert grounding.calculate_ground_height(
        {"left": (0.0, 2.0, 0.0), "right": (0.0, 3.0, 0.0)},
        ground_offset=0.25,
    ) == pytest.approx(2.25)


def test_selected_ground_reference_overrides_automatic_foot_height() -> None:
    reference = grounding.GroundReference(height=4.0, source="maya_plane", node="|ground")

    assert grounding.calculate_ground_height(
        {},
        ground_offset=0.25,
        ground_reference=reference,
    ) == pytest.approx(4.25)
    result = grounding.ground_frames(
        (_frame(1, 4.0, 4.0), _frame(2, 4.0, 4.0)),
        {},
        ground_reference=reference,
    )
    assert result.ground_y == pytest.approx(4.0)
    assert result.ground_reference == reference
    assert result.to_dict()["ground_reference"]["source"] == "maya_plane"


def test_single_support_correction_prevents_penetration() -> None:
    result = grounding.ground_frames(
        (_frame(1, -0.02, 0.2), _frame(2, 0.0, 0.2), _frame(3, 0.0, 0.2)),
        {"left_foot": (0.0, 0.0, 0.0), "right_foot": (0.0, 0.0, 0.0)},
    )

    assert all(not frame.penetration for frame in result.frames)
    assert result.frames[0].correction == pytest.approx(0.02)
    assert all(frame.support_foot == "left_foot" for frame in result.frames)
    assert not result.diagnostics


def test_close_double_support_stays_below_one_centimeter_residual() -> None:
    result = grounding.ground_frames(
        (_frame(1, 0.0, 0.004), _frame(2, 0.0, 0.004), _frame(3, 0.0, 0.004)),
        {"left_foot": (0.0, 0.0, 0.0), "right_foot": (0.0, 0.0, 0.0)},
    )

    assert all(frame.support_foot == "left_foot+right_foot" for frame in result.frames)
    assert max(max(frame.residuals.values()) for frame in result.frames) < 0.01


def test_conflicting_double_support_selects_stable_foot_and_warns() -> None:
    result = grounding.ground_frames(
        (_frame(1, 0.0, 0.08), _frame(2, 0.0, 0.08), _frame(3, 0.0, 0.08)),
        {"left_foot": (0.0, 0.0, 0.0), "right_foot": (0.0, 0.0, 0.0)},
    )

    assert all(frame.support_foot == "left_foot" for frame in result.frames)
    assert result.diagnostics[0].code == "GROUNDING_DOUBLE_FOOT_CONFLICT"
    assert result.diagnostics[0].level.value == "warning"


def test_no_stable_support_is_reported_without_allowing_penetration() -> None:
    result = grounding.ground_frames(
        (_frame(1, 0.0, 0.0), _frame(2, 0.2, 0.2), _frame(3, 0.0, 0.0)),
        {"left_foot": (0.0, 0.0, 0.0), "right_foot": (0.0, 0.0, 0.0)},
    )

    assert any(item.code == "GROUNDING_NO_STABLE_SUPPORT" for item in result.diagnostics)
    assert all(not frame.penetration for frame in result.frames)


def test_ground_cache_only_changes_root_translation() -> None:
    identity = math3d.identity_matrix()
    cache = RetargetCache(
        frames=(
            CacheFrame(
                1,
                (
                    FrameTransform("target:hips", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
                    FrameTransform("target:spine", (0.1, 0.0, 0.0), (0.0, 2.0, 0.0)),
                ),
            ),
        )
    )

    result = grounding.ground_cache(
        cache,
        {1: {"left_foot": (0.0, -0.02, 0.0), "right_foot": (0.0, 0.2, 0.0)}},
        {"left_foot": (0.0, 0.0, 0.0), "right_foot": (0.0, 0.0, 0.0)},
        "target:hips",
    )

    assert result.cache is not None
    assert result.cache.frames[0].transforms[0].translation[1] == pytest.approx(0.02)
    assert result.cache.frames[0].transforms[1].translation == (0.0, 2.0, 0.0)
    assert identity == math3d.identity_matrix()
