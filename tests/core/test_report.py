import json

import pytest

from retarget_pro.core import grounding, report
from retarget_pro.core.types import Diagnostic, DiagnosticLevel


def _grounding_result() -> grounding.GroundingResult:
    frames = (
        grounding.GroundingFrameInput(
            frame=1,
            root_translation=(0.0, 0.0, 0.0),
            foot_positions={
                "right_foot": (0.0, 0.004, 0.0),
                "left_foot": (0.0, 0.0, 0.0),
            },
        ),
        grounding.GroundingFrameInput(
            frame=2,
            root_translation=(0.0, 0.0, 0.0),
            foot_positions={
                "right_foot": (0.0, 0.004, 0.0),
                "left_foot": (0.0, 0.0, 0.0),
            },
        ),
    )
    return grounding.ground_frames(
        frames,
        {"left_foot": (0.0, 0.0, 0.0), "right_foot": (0.0, 0.0, 0.0)},
    )


def test_grounding_report_is_deterministic_and_accepts_valid_result() -> None:
    result = _grounding_result()
    first = report.build_grounding_report(result, elapsed_seconds=0.25)
    second = report.build_grounding_report(result, elapsed_seconds=0.25)

    assert first.to_dict() == second.to_dict()
    assert first.passed is True
    assert first.contact_frames == (1, 2)
    assert first.penetration_frames == ()
    assert first.max_foot_error == pytest.approx(0.004)
    assert first.to_dict()["grounding_parameters"] == {
        "contact_height_threshold": 0.1,
        "double_foot_error_threshold": 0.05,
        "min_contact_frames": 2,
        "smoothing_window": 3,
        "speed_threshold": 0.05,
    }
    assert json.loads(first.to_json()) == first.to_dict()


def test_grounding_report_includes_frame_errors_and_warnings(tmp_path) -> None:
    result = _grounding_result()
    warning = Diagnostic.warning(
        "GROUNDING_DOUBLE_FOOT_CONFLICT",
        "Feet differ.",
        {"frames": [2]},
    )
    result = grounding.GroundingResult(
        ground_y=result.ground_y,
        frames=result.frames,
        diagnostics=(warning,),
    )
    built = report.build_grounding_report(result)

    assert built.frames[0]["residuals"] == {"left_foot": 0.0, "right_foot": 0.004}
    assert built.frames[0]["errors"] == {"left_foot": 0.0, "right_foot": 0.004}
    assert built.warnings[0].level is DiagnosticLevel.WARNING
    output = built.write_json(tmp_path / "grounding.json")
    assert output.read_text(encoding="utf-8") == built.to_json()
    assert json.loads(output.read_text(encoding="utf-8"))["warnings"][0]["code"] == (
        "GROUNDING_DOUBLE_FOOT_CONFLICT"
    )


def test_grounding_report_fails_when_error_reaches_one_centimeter() -> None:
    result = grounding.GroundingResult(
        ground_y=0.0,
        frames=(
            grounding.GroundingFrameResult(
                frame=10,
                root_translation=(0.0, 0.0, 0.0),
                correction=0.0,
                stable_feet=("left_foot",),
                support_foot="left_foot",
                residuals={"left_foot": 0.01},
                penetration=False,
            ),
        ),
    )

    built = report.build_grounding_report(result)

    assert built.passed is False
    assert built.max_foot_error == pytest.approx(0.01)
    assert built.penetration_frames == ()


def test_grounding_report_rejects_invalid_elapsed_and_missing_parent(tmp_path) -> None:
    with pytest.raises(ValueError, match="elapsed_seconds"):
        report.build_grounding_report(_grounding_result(), elapsed_seconds=-1.0)
    with pytest.raises(ValueError, match="parent directory"):
        report.build_grounding_report(_grounding_result()).write_json(
            tmp_path / "missing" / "grounding.json"
        )
