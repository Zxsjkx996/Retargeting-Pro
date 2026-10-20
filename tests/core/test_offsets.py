import math

import pytest

from retarget_pro.core import offsets
from retarget_pro.core.math3d import identity_matrix
from retarget_pro.core.types import (
    CacheFrame,
    FrameTransform,
    JointTransformSample,
    OffsetSettings,
    RetargetCache,
)


def _sample(
    joint_name: str,
    frame: int,
    translation=(0.0, 0.0, 0.0),
) -> JointTransformSample:
    return JointTransformSample(
        frame=frame,
        joint_name=joint_name,
        parent=None,
        world_matrix=identity_matrix(),
        local_matrix=identity_matrix(),
        translation=translation,
        rotation=(0.0, 0.0, 0.0),
        scale=(1.0, 1.0, 1.0),
        shear=(0.0, 0.0, 0.0),
        joint_orient=(0.0, 0.0, 0.0),
        rotate_axis=(0.0, 0.0, 0.0),
        rotate_order="xyz",
    )


def test_zero_offsets_leave_cache_unchanged_and_nonzero_offsets_apply_by_role() -> None:
    cache = RetargetCache(
        frames=(
            CacheFrame(
                1,
                (
                    FrameTransform("left_knee", (0.1, 0.2, 0.3), (0.0, 0.0, 0.0)),
                    FrameTransform("left_clavicle", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
                ),
            ),
        )
    )
    zero = OffsetSettings()
    assert offsets.apply_cache_offsets(cache, zero).to_dict() == cache.to_dict()

    updated = offsets.apply_cache_offsets(
        cache,
        OffsetSettings(
            knee_twist={"left_knee": math.pi / 2.0},
            shoulder_offset=(1.0, 2.0, 3.0),
        ),
        knee_joints=("left_knee",),
        shoulder_joints=("left_clavicle",),
    )
    assert updated.frames[0].transforms[0].rotation[0] == pytest.approx(
        0.1 + math.pi / 2.0
    )
    assert updated.frames[0].transforms[1].translation == (1.0, 2.0, 3.0)
    assert cache.frames[0].transforms[0].rotation == (0.1, 0.2, 0.3)


def test_knee_valgus_is_aggregated_into_one_warning() -> None:
    diagnostics = offsets.detect_knee_valgus(
        (
            offsets.KneePoseSample(
                1,
                "left",
                (-1.0, 2.0, 0.0),
                (0.2, 1.0, 0.0),
                (-1.0, 0.0, 0.0),
            ),
            offsets.KneePoseSample(
                2,
                "right",
                (1.0, 2.0, 0.0),
                (-0.2, 1.0, 0.0),
                (1.0, 0.0, 0.0),
            ),
        ),
        threshold=0.1,
    )

    assert len(diagnostics) == 1
    assert diagnostics[0].code == "KNEE_VALGUS_DETECTED"
    assert len(diagnostics[0].details["cases"]) == 2


def test_non_root_translation_animation_is_aggregated_and_root_is_ignored() -> None:
    diagnostics = offsets.detect_non_root_translation_animation(
        (
            _sample("hips", 1, (1.0, 0.0, 0.0)),
            _sample("spine", 1, (0.0, 0.1, 0.0)),
            _sample("spine", 2, (0.0, 0.2, 0.0)),
        ),
        "hips",
    )

    assert len(diagnostics) == 1
    assert diagnostics[0].code == "NON_ROOT_TRANSLATION_IGNORED"
    assert diagnostics[0].details["joints"] == ["spine"]
    assert diagnostics[0].details["frames"]["spine"] == [1, 2]


def test_zero_diagnostics_are_returned_for_valid_animation() -> None:
    assert offsets.detect_knee_valgus(()) == ()
    assert offsets.detect_non_root_translation_animation((_sample("hips", 1),), "hips") == ()
