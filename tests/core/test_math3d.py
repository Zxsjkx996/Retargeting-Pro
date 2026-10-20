import inspect
import pytest

from retarget_pro.core import math3d


def test_math3d_is_an_importable_maya_independent_scaffold() -> None:
    assert math3d.__name__ == "retarget_pro.core.math3d"
    assert "import maya" not in inspect.getsource(math3d)


def test_identity_composition_and_point_transform_follow_row_major_contract() -> None:
    identity = math3d.identity_matrix()
    translate = math3d.translation_matrix((2.0, 3.0, 4.0))

    assert math3d.matrix_multiply(identity, translate) == translate
    assert math3d.transform_point(translate, (1.0, 1.0, 1.0)) == (3.0, 4.0, 5.0)


def test_inverse_round_trip_for_affine_transform() -> None:
    rotation = math3d.euler_to_matrix((0.2, -0.4, 0.7), order="xyz")
    transform = math3d.matrix_multiply(rotation, math3d.translation_matrix((2.0, -1.0, 3.0)))
    inverse = math3d.matrix_inverse(transform)
    result = math3d.matrix_multiply(transform, inverse)

    assert result == pytest.approx(math3d.identity_matrix(), abs=1e-9)
    restored_point = math3d.transform_point(
        inverse,
        math3d.transform_point(transform, (1.0, 2.0, 3.0)),
    )
    assert restored_point == pytest.approx((1.0, 2.0, 3.0), abs=1e-9)


def test_reference_delta_retargets_a_reference_pose() -> None:
    source_reference = math3d.translation_matrix((1.0, 0.0, 0.0))
    target_reference = math3d.translation_matrix((5.0, 0.0, 0.0))
    source_current = math3d.translation_matrix((3.0, 0.0, 0.0))

    delta = math3d.reference_delta(source_reference, target_reference)
    target_current = math3d.apply_reference_delta(
        source_reference,
        source_current,
        target_reference,
    )

    assert math3d.transform_point(delta, (0.0, 0.0, 0.0)) == pytest.approx(
        (4.0, 0.0, 0.0)
    )
    assert math3d.transform_point(target_current, (0.0, 0.0, 0.0)) == pytest.approx(
        (7.0, 0.0, 0.0)
    )


def test_euler_matrix_round_trip_supports_all_maya_orders() -> None:
    angles = (0.31, -0.47, 0.83)
    for order in ("xyz", "xzy", "yxz", "yzx", "zxy", "zyx"):
        matrix = math3d.euler_to_matrix(angles, order=order)
        restored = math3d.matrix_to_euler(matrix, order=order)
        rebuilt = math3d.euler_to_matrix(restored, order=order)
        assert rebuilt == pytest.approx(matrix, abs=1e-9), order


def test_invalid_and_singular_matrices_raise_stable_diagnostics() -> None:
    with pytest.raises(math3d.Math3DError) as invalid:
        math3d.validate_matrix((1.0, 2.0, 3.0))
    assert invalid.value.diagnostic.code == "INVALID_MATRIX_SHAPE"

    with pytest.raises(math3d.Math3DError) as singular:
        math3d.matrix_inverse((0.0,) * 16)
    assert singular.value.diagnostic.code == "SINGULAR_MATRIX"

    with pytest.raises(math3d.Math3DError) as order_error:
        math3d.euler_to_matrix((0.0, 0.0, 0.0), order="bad")
    assert order_error.value.diagnostic.code == "INVALID_ROTATION_ORDER"
