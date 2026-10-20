import pytest

from retarget_pro.core.selection import refresh_skeleton_selection, recommend_skeletons
from retarget_pro.core.types import AnimationConflict, JointSpec, SkeletonSnapshot


def _snapshot(root: str, animated: bool) -> SkeletonSnapshot:
    return SkeletonSnapshot(
        root_name=root,
        joints=(
            JointSpec(root, None, has_animation=animated),
            JointSpec(root + ":spine", root, has_animation=animated),
        ),
        has_animation=animated,
    )


def test_recommendation_prefers_animated_source_and_valid_static_target() -> None:
    source = _snapshot("source:hips", True)
    target = _snapshot("target:hips", False)
    fallback = _snapshot("fallback:hips", False)

    selection = recommend_skeletons(
        (target, fallback, source),
        required_valid={source.root_name: True, target.root_name: True, fallback.root_name: False},
    )

    assert selection.source_root == source.root_name
    assert selection.target_root == target.root_name
    assert selection.source_options == (source.root_name, fallback.root_name, target.root_name)
    assert selection.target_options == (target.root_name, source.root_name, fallback.root_name)


def test_refresh_preserves_user_overrides_and_replaces_removed_roots() -> None:
    source = _snapshot("source:hips", True)
    target = _snapshot("target:hips", False)
    extra = _snapshot("extra:hips", False)
    initial = recommend_skeletons((source, target))
    overridden = type(initial)(
        source_root=target.root_name,
        target_root=source.root_name,
        source_options=initial.source_options,
        target_options=initial.target_options,
    )

    refreshed = refresh_skeleton_selection((source, target, extra), overridden)
    assert refreshed.source_root == target.root_name
    assert refreshed.target_root == source.root_name

    removed = refresh_skeleton_selection((source, extra), overridden)
    assert removed.source_root == source.root_name
    assert removed.target_root == extra.root_name


def test_selection_contract_and_animation_conflict_contract_reject_invalid_values() -> None:
    source = _snapshot("source:hips", True)
    target = _snapshot("target:hips", False)
    selection = recommend_skeletons((source, target))
    assert selection.to_dict()["source_root"] == "source:hips"

    conflict = AnimationConflict(1, 24, ("target:hips",), ("target:hips.translateX",))
    assert conflict.has_conflict is True
    assert conflict.to_dict()["channels"] == ["target:hips.translateX"]
    with pytest.raises(ValueError, match="start_frame"):
        AnimationConflict(24, 1)
