import inspect
import math

import pytest

import retarget_pro
from retarget_pro.core import retarget
from retarget_pro.core import math3d
from retarget_pro.core.types import MappingEntry, MappingSet, ReferencePose


def test_retarget_is_an_importable_maya_independent_scaffold() -> None:
    assert retarget.__name__ == "retarget_pro.core.retarget"
    assert "import maya" not in inspect.getsource(retarget)
    assert retarget_pro.__version__ == "0.1.0.dev0"
    assert callable(retarget_pro.launch)


def test_single_joint_reference_delta_returns_expected_rotation() -> None:
    source_reference = math3d.identity_matrix()
    source_current = math3d.euler_to_matrix((0.0, 0.0, 0.3))
    target_reference = math3d.euler_to_matrix((0.0, 0.0, 0.7))

    rotation = retarget.retarget_joint_rotation(
        source_reference,
        source_current,
        target_reference,
    )

    assert math3d.euler_to_matrix(rotation) == pytest.approx(
        math3d.euler_to_matrix((0.0, 0.0, 1.0)),
        abs=1e-9,
    )


def test_non_root_translation_is_not_written_but_root_translation_is_retained() -> None:
    source_reference = math3d.translation_matrix((1.0, 2.0, 3.0))
    source_current = math3d.translation_matrix((4.0, 8.0, 12.0))
    target_reference = math3d.translation_matrix((10.0, 20.0, 30.0))

    non_root = retarget.retarget_joint_transform(
        "source:spine",
        "target:spine",
        source_reference,
        source_current,
        target_reference,
    )
    root = retarget.retarget_joint_transform(
        "source:hips",
        "target:hips",
        source_reference,
        source_current,
        target_reference,
        is_root=True,
    )

    assert non_root.translation == (0.0, 0.0, 0.0)
    assert root.translation == pytest.approx((13.0, 26.0, 39.0))


def test_frame_and_sequence_retarget_create_sorted_cache() -> None:
    mapping = MappingSet(
        entries=(
            MappingEntry("source:hips", "target:hips", 1.0),
            MappingEntry("source:spine", "target:spine", 1.0),
        )
    )
    source_reference = ReferencePose(
        frame=1,
        matrices={
            "source:hips": math3d.identity_matrix(),
            "source:spine": math3d.identity_matrix(),
        },
    )
    target_reference = ReferencePose(
        frame=1,
        matrices={
            "target:hips": math3d.identity_matrix(),
            "target:spine": math3d.identity_matrix(),
        },
    )
    source_frames = {
        2: {
            "source:hips": math3d.translation_matrix((2.0, 0.0, 0.0)),
            "source:spine": math3d.translation_matrix((0.0, 3.0, 0.0)),
        },
        1: {
            "source:hips": math3d.translation_matrix((1.0, 0.0, 0.0)),
            "source:spine": math3d.translation_matrix((0.0, 2.0, 0.0)),
        },
    }

    cache = retarget.retarget_frames(
        source_frames,
        source_reference,
        target_reference,
        mapping,
        root_joint="source:hips",
    )

    assert [frame.frame for frame in cache.frames] == [1, 2]
    assert cache.frames[0].transforms[0].translation == pytest.approx((1.0, 0.0, 0.0))
    assert cache.frames[0].transforms[1].translation == (0.0, 0.0, 0.0)


def test_retarget_reports_missing_input_and_rejects_non_integer_frame() -> None:
    mapping = MappingSet(entries=(MappingEntry("source:hips", "target:hips", 1.0),))
    identity_pose = ReferencePose(frame=1, matrices={"source:hips": math3d.identity_matrix()})

    with pytest.raises(retarget.RetargetError) as missing:
        retarget.retarget_frame(
            1,
            {},
            identity_pose,
            {"target:hips": math3d.identity_matrix()},
            mapping,
        )
    assert missing.value.diagnostic.code == "MISSING_SOURCE_CURRENT_MATRIX"

    with pytest.raises(retarget.RetargetError) as non_integer:
        retarget.retarget_frame(
            1.5,
            {},
            identity_pose,
            {"target:hips": math3d.identity_matrix()},
            mapping,
        )
    assert non_integer.value.diagnostic.code == "NON_INTEGER_FRAME"


def test_reference_height_uses_mean_hips_to_foot_distance() -> None:
    height = retarget.reference_height(
        (0.0, 10.0, 0.0),
        ((-3.0, 0.0, 0.0), (3.0, 0.0, 0.0)),
    )

    assert height == pytest.approx((math.sqrt(109.0) + math.sqrt(109.0)) / 2.0)
    assert retarget.root_scale_ratio(10.0, 5.0) == pytest.approx(0.5)


def test_root_translation_scales_displacement_and_in_place_keeps_vertical_motion() -> None:
    translated = retarget.retarget_root_translation(
        (10.0, 2.0, 4.0),
        (14.0, 8.0, 10.0),
        (100.0, 20.0, 40.0),
        0.5,
    )
    in_place = retarget.retarget_root_translation(
        (10.0, 2.0, 4.0),
        (14.0, 8.0, 10.0),
        (100.0, 20.0, 40.0),
        0.5,
        preserve_horizontal=False,
    )

    assert translated == pytest.approx((102.0, 23.0, 43.0))
    assert in_place == pytest.approx((100.0, 23.0, 40.0))


def test_root_scale_rejects_zero_height_and_missing_feet() -> None:
    with pytest.raises(retarget.RetargetError) as zero_height:
        retarget.reference_height((0.0, 0.0, 0.0), ((0.0, 0.0, 0.0),))
    assert zero_height.value.diagnostic.code == "ZERO_REFERENCE_HEIGHT"

    with pytest.raises(retarget.RetargetError) as missing_feet:
        retarget.reference_height((0.0, 1.0, 0.0), ())
    assert missing_feet.value.diagnostic.code == "MISSING_REFERENCE_FEET"

    with pytest.raises(retarget.RetargetError) as bad_ratio:
        retarget.scale_root_displacement((1.0, 0.0, 0.0), 0.0)
    assert bad_ratio.value.diagnostic.code == "INVALID_ROOT_SCALE"
