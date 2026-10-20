import json

import pytest

from retarget_pro.core import pose_candidates


def _pose(frame: int, arm_y: float, arm_x: float = 1.0) -> pose_candidates.PoseFrame:
    return pose_candidates.PoseFrame(
        frame=frame,
        positions={
            "left_shoulder": (-1.0, 2.0, 0.0),
            "right_shoulder": (1.0, 2.0, 0.0),
            "left_elbow": (-1.0 - arm_x, 2.0 + arm_y, 0.0),
            "right_elbow": (1.0 + arm_x, 2.0 + arm_y, 0.0),
            "left_hip": (-0.5, 1.0, 0.0),
            "right_hip": (0.5, 1.0, 0.0),
            "left_knee": (-0.5, 0.0, 0.0),
            "right_knee": (0.5, 0.0, 0.0),
        },
    )


def test_t_and_a_frames_are_ranked_for_their_matching_pose() -> None:
    t_pose = _pose(10, 0.0)
    diagonal = 2.0**-0.5
    a_pose = _pose(20, -diagonal, diagonal)

    result = pose_candidates.find_reference_pose_candidates(
        (t_pose, a_pose),
        top_n=1,
        minimum_score=0.9,
    )

    assert result.for_pose("T")[0].frame == 10
    assert result.for_pose("A")[0].frame == 20
    assert result.for_pose("T")[0].score == pytest.approx(1.0)
    assert result.for_pose("A")[0].confidence == pytest.approx(1.0)
    assert result.diagnostics == ()


def test_no_standard_pose_returns_warning_without_mutating_input() -> None:
    frames = [_pose(1, 1.0, 0.0)]
    before = frames[0].to_dict()

    result = pose_candidates.find_reference_pose_candidates(frames)

    assert result.candidates == ()
    assert any(item.code == "REFERENCE_POSE_NO_CANDIDATE" for item in result.diagnostics)
    assert frames[0].to_dict() == before


def test_missing_joints_are_reported_once_and_valid_frames_remain_ranked() -> None:
    missing = pose_candidates.PoseFrame(
        frame=1,
        positions={"left_shoulder": (0.0, 0.0, 0.0)},
    )
    result = pose_candidates.find_reference_pose_candidates((missing, _pose(2, 0.0)))

    assert result.candidates
    assert any(item.code == "REFERENCE_POSE_JOINTS_MISSING" for item in result.diagnostics)


def test_invalid_frame_and_duplicate_frame_have_stable_diagnostics() -> None:
    result = pose_candidates.find_reference_pose_candidates(
        (
            {"frame": 3, "positions": _pose(3, 0.0).positions},
            {"frame": 3, "positions": _pose(3, 0.0).positions},
            {"frame": 4, "positions": {"left_shoulder": (0.0, 0.0, 0.0)}},
            {"frame": "bad", "positions": {}},
        ),
        minimum_score=0.9,
    )

    codes = [item.code for item in result.diagnostics]
    assert codes == [
        "REFERENCE_POSE_FRAME_INVALID",
        "REFERENCE_POSE_DUPLICATE_FRAME",
        "REFERENCE_POSE_JOINTS_MISSING",
    ]
    json.dumps(result.to_dict(), allow_nan=False)


def test_invalid_configuration_is_rejected() -> None:
    with pytest.raises(ValueError, match="top_n"):
        pose_candidates.find_reference_pose_candidates((), top_n=0)
    with pytest.raises(ValueError, match="minimum_score"):
        pose_candidates.find_reference_pose_candidates((), minimum_score=1.1)
