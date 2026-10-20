import json

import pytest

from retarget_pro.core import bvh


BVH_TEXT = """HIERARCHY
ROOT Hips
{
  OFFSET 0 0 0
  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
  JOINT Chest
  {
    OFFSET 0 10 0
    CHANNELS 3 Zrotation Xrotation Yrotation
    End Site
    {
      OFFSET 0 5 0
    }
  }
}
MOTION
Frames: 2
Frame Time: 0.0333333
0 0 0 0 0 0 0 0 0
1 2 3 10 20 30 4 5 6
"""


def test_bvh_parses_hierarchy_channels_motion_and_rest_pose() -> None:
    document = bvh.parse_bvh_text(BVH_TEXT)

    assert document.root_name == "Hips"
    assert [joint.name for joint in document.joints] == ["Hips", "Chest"]
    assert document.joints[0].channels[:3] == ("Xposition", "Yposition", "Zposition")
    assert document.joints[1].parent == "Hips"
    assert document.joints[1].offset == (0.0, 10.0, 0.0)
    assert document.frame_count == 2
    assert document.channel_count == 9
    assert document.fps == pytest.approx(30.00003, rel=1e-4)
    assert document.rest_positions == {"Hips": (0.0, 0.0, 0.0), "Chest": (0.0, 10.0, 0.0)}
    assert document.rest_pose.frame == 1
    assert document.rest_pose.matrices["Chest"][7] == pytest.approx(10.0)
    json.dumps(document.to_dict(), allow_nan=False)


@pytest.mark.parametrize(
    ("text", "code", "field"),
    (
        ("", "BVH_EMPTY", None),
        ("MOTION\nFrames: 1\nFrame Time: 0.03\n0", "BVH_SYNTAX_INVALID", "HIERARCHY"),
        (BVH_TEXT.replace("Frame Time: 0.0333333", "Frame Time: bad"), "BVH_FIELD_INVALID", "Frame Time"),
        (BVH_TEXT.replace("0 0 0 0 0 0 0 0 0", "0 0 0"), "BVH_FIELD_INVALID", "motion frame 1"),
        (BVH_TEXT.replace("CHANNELS 3 Zrotation Xrotation Yrotation", "CHANNELS 1 Qrotation"), "BVH_CHANNEL_UNSUPPORTED", "CHANNELS"),
    ),
)
def test_bvh_malformed_input_has_stable_code_and_field(text: str, code: str, field: str | None) -> None:
    with pytest.raises(bvh.BvhError) as error:
        bvh.parse_bvh_text(text)

    assert error.value.diagnostic.code == code
    if field is not None:
        assert error.value.diagnostic.details["field"] == field


def test_load_bvh_reports_path_and_rejects_unsupported_extension(tmp_path) -> None:
    path = tmp_path / "sample.bvh"
    path.write_text(BVH_TEXT, encoding="utf-8")
    assert bvh.load_bvh(path).frame_count == 2

    with pytest.raises(bvh.BvhError) as error:
        bvh.load_bvh(tmp_path / "sample.txt")
    assert error.value.diagnostic.code == "UNSUPPORTED_FILE_TYPE"
