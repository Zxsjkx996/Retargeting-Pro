import json

import pytest

from retarget_pro.core import root_motion
from retarget_pro.core.types import CacheFrame, FrameTransform, RetargetCache


def _cache(positions=((0.0, 1.0, 0.0), (1.0, 1.0, 0.5), (2.0, 1.0, 1.0))):
    return RetargetCache(
        frames=tuple(
            CacheFrame(
                index + 1,
                (
                    FrameTransform(
                        "root",
                        (0.25, 0.1 * index, -0.5),
                        position,
                    ),
                    FrameTransform("spine", (0.2, 0.3, 0.4), (0.0, 2.0, 0.0)),
                ),
            )
            for index, position in enumerate(positions)
        )
    )


def test_extracts_30fps_horizontal_curve_yaw_and_meta_curves() -> None:
    curve = root_motion.extract_root_motion(_cache(), "root")

    assert curve.start_frame == 1
    assert curve.end_frame == 3
    assert curve.step_displacement == pytest.approx((2.0, 1.0))
    assert curve.samples[1].yaw == pytest.approx(0.1)
    assert curve.meta_curves == {
        "Alpha": (1.0, 1.0, 1.0),
        "Loop": (1.0, 1.0, 1.0),
        "SpeedScale": (1.0, 1.0, 1.0),
    }
    json.dumps(curve.to_dict(), allow_nan=False)


def test_in_place_conversion_requires_equal_endpoints_and_preserves_yaw_only() -> None:
    loop_cache = _cache(
        positions=((0.0, 1.0, 0.0), (0.5, 1.0, 0.5), (0.0, 1.0, 0.0))
    )
    curve = root_motion.extract_root_motion(loop_cache, "root")
    in_place = root_motion.make_in_place_cache(loop_cache, "root", curve)
    root_transforms = [frame.transforms[0] for frame in in_place.frames]

    assert root_transforms[0].translation == (0.0, 1.0, 0.0)
    assert root_transforms[0].translation == root_transforms[-1].translation
    assert all(transform.rotation[0] == 0.0 and transform.rotation[2] == 0.0 for transform in root_transforms)
    assert root_transforms[1].translation == (0.5, 1.0, 0.5)


def test_round_trip_recombines_in_place_cache_to_original_horizontal_motion() -> None:
    original = _cache(positions=((10.0, 1.0, 5.0), (11.0, 1.0, 5.5), (10.0, 1.0, 5.0)))
    curve = root_motion.extract_root_motion(original, "root")
    in_place = root_motion.make_in_place_cache(original, "root", curve)
    recombined = root_motion.combine_in_place_and_motion(in_place, curve, "root")

    for before, after in zip(original.frames, recombined.frames):
        assert after.transforms[0].translation == pytest.approx(before.transforms[0].translation)
        assert after.transforms[0].rotation[1] == pytest.approx(before.transforms[0].rotation[1])
        assert after.transforms[0].rotation[0] == 0.0
        assert after.transforms[0].rotation[2] == 0.0
        assert after.transforms[1].to_dict() == before.transforms[1].to_dict()


def test_contract_and_input_validation_return_stable_diagnostics() -> None:
    with pytest.raises(ValueError, match="scale"):
        root_motion.RootMotionContract(scale=(1.0, 2.0, 1.0))
    with pytest.raises(root_motion.RootMotionError) as parent_error:
        root_motion.extract_root_motion(_cache(), "root", root_parent="|group")
    assert parent_error.value.diagnostic.code == "ROOT_MOTION_ROOT_NOT_TOP_LEVEL"

    with pytest.raises(root_motion.RootMotionError) as frame_error:
        root_motion.extract_root_motion(
            RetargetCache(frames=(_cache().frames[0], _cache().frames[2])),
            "root",
        )
    assert frame_error.value.diagnostic.code == "ROOT_MOTION_FRAMES_NOT_CONTIGUOUS"


def test_in_place_rejects_non_looping_motion() -> None:
    curve = root_motion.extract_root_motion(_cache(), "root")

    with pytest.raises(root_motion.RootMotionError) as error:
        root_motion.make_in_place_cache(_cache(), "root", curve)

    assert error.value.diagnostic.code == "ROOT_MOTION_IN_PLACE_LOOP_MISMATCH"
