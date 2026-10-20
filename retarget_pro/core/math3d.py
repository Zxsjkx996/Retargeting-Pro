"""Dependency-free row-major 4x4 math for column-vector transforms."""

from __future__ import annotations

import math
from typing import Sequence

from .types import Diagnostic


Matrix4 = tuple[float, ...]
Vector3 = tuple[float, float, float]
_EPSILON = 1e-10
_AXES2TUPLE = {
    "sxyz": (0, 0, 0, 0),
    "sxzy": (0, 1, 0, 0),
    "syxz": (1, 1, 0, 0),
    "syzx": (1, 0, 0, 0),
    "szxy": (2, 0, 0, 0),
    "szyx": (2, 1, 0, 0),
}
_NEXT_AXIS = (1, 2, 0, 1)


class Math3DError(ValueError):
    """Raised when a matrix or rotation cannot satisfy the core math contract."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> Math3DError:
    return Math3DError(Diagnostic.blocking(code, message, details or {}))


def _coerce_matrix(matrix: Sequence[float] | Sequence[Sequence[float]]) -> Matrix4:
    """Normalize a flat or nested 4x4 matrix into row-major storage."""
    try:
        if len(matrix) == 4 and all(hasattr(row, "__len__") for row in matrix):
            values = tuple(
                float(item) for row in matrix for item in row  # type: ignore[union-attr]
            )
        else:
            values = tuple(float(item) for item in matrix)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise _error("INVALID_MATRIX_VALUES", "Matrix values must be numeric.") from exc
    if len(values) != 16:
        raise _error(
            "INVALID_MATRIX_SHAPE",
            "Matrix must contain exactly 16 values.",
            {"value_count": len(values)},
        )
    if not all(math.isfinite(value) for value in values):
        raise _error("NON_FINITE_MATRIX", "Matrix values must be finite numbers.")
    return values


def validate_matrix(matrix: Sequence[float] | Sequence[Sequence[float]]) -> Matrix4:
    """Validate and normalize a row-major 4x4 matrix."""
    return _coerce_matrix(matrix)


def identity_matrix() -> Matrix4:
    """Return the 4x4 identity matrix in row-major order."""
    return (
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
    )


def translation_matrix(translation: Sequence[float]) -> Matrix4:
    """Return a translation matrix using scene-unit values."""
    if len(translation) != 3:
        raise _error("INVALID_VECTOR", "Translation must contain exactly 3 values.")
    values = tuple(float(value) for value in translation)
    if not all(math.isfinite(value) for value in values):
        raise _error("NON_FINITE_VECTOR", "Translation values must be finite numbers.")
    return (
        1.0,
        0.0,
        0.0,
        values[0],
        0.0,
        1.0,
        0.0,
        values[1],
        0.0,
        0.0,
        1.0,
        values[2],
        0.0,
        0.0,
        0.0,
        1.0,
    )


def matrix_multiply(left: Sequence[float], right: Sequence[float]) -> Matrix4:
    """Multiply two row-major 4x4 matrices for column-vector use."""
    left_values = _coerce_matrix(left)
    right_values = _coerce_matrix(right)
    return tuple(
        sum(left_values[row * 4 + index] * right_values[index * 4 + column] for index in range(4))
        for row in range(4)
        for column in range(4)
    )


def matrix_inverse(matrix: Sequence[float]) -> Matrix4:
    """Return a matrix inverse or raise a diagnostic-bearing singular error."""
    values = _coerce_matrix(matrix)
    rows = [
        [values[row * 4 + column] for column in range(4)]
        + [1.0 if row == column else 0.0 for column in range(4)]
        for row in range(4)
    ]
    for column in range(4):
        pivot_row = max(range(column, 4), key=lambda row: abs(rows[row][column]))
        pivot = rows[pivot_row][column]
        if abs(pivot) <= _EPSILON:
            raise _error("SINGULAR_MATRIX", "Matrix is not invertible.")
        if pivot_row != column:
            rows[column], rows[pivot_row] = rows[pivot_row], rows[column]
        pivot = rows[column][column]
        rows[column] = [value / pivot for value in rows[column]]
        for row in range(4):
            if row == column:
                continue
            factor = rows[row][column]
            if abs(factor) <= _EPSILON:
                continue
            rows[row] = [
                rows[row][index] - factor * rows[column][index] for index in range(8)
            ]
    return tuple(rows[row][column] for row in range(4) for column in range(4, 8))


def transform_point(matrix: Sequence[float], point: Sequence[float]) -> Vector3:
    """Transform a 3D point with a row-major matrix and homogeneous divide."""
    values = _coerce_matrix(matrix)
    if len(point) != 3:
        raise _error("INVALID_VECTOR", "Point must contain exactly 3 values.")
    x, y, z = (float(value) for value in point)
    if not all(math.isfinite(value) for value in (x, y, z)):
        raise _error("NON_FINITE_VECTOR", "Point values must be finite numbers.")
    result = (
        values[0] * x + values[1] * y + values[2] * z + values[3],
        values[4] * x + values[5] * y + values[6] * z + values[7],
        values[8] * x + values[9] * y + values[10] * z + values[11],
        values[12] * x + values[13] * y + values[14] * z + values[15],
    )
    if abs(result[3]) <= _EPSILON:
        raise _error(
            "INVALID_HOMOGENEOUS_POINT",
            "Transformed point has zero homogeneous weight.",
        )
    return (result[0] / result[3], result[1] / result[3], result[2] / result[3])


def reference_delta(
    source_reference: Sequence[float],
    target_reference: Sequence[float],
) -> Matrix4:
    """Return target-reference multiplied by the inverse source-reference."""
    return matrix_multiply(target_reference, matrix_inverse(source_reference))


def apply_reference_delta(
    source_reference: Sequence[float],
    source_current: Sequence[float],
    target_reference: Sequence[float],
) -> Matrix4:
    """Map a source current transform through source and target reference poses."""
    return matrix_multiply(reference_delta(source_reference, target_reference), source_current)


def _rotation_order(order: str) -> tuple[int, int, int, int]:
    if order not in {"xyz", "xzy", "yxz", "yzx", "zxy", "zyx"}:
        raise _error(
            "INVALID_ROTATION_ORDER",
            "Rotation order must be one of xyz, xzy, yxz, yzx, zxy, zyx.",
        )
    return _AXES2TUPLE["s" + order]


def euler_to_matrix(rotation: Sequence[float], order: str = "xyz") -> Matrix4:
    """Convert radians in a Maya-style rotation order to a 4x4 matrix."""
    if len(rotation) != 3:
        raise _error("INVALID_ROTATION", "Euler rotation must contain exactly 3 values.")
    ai, aj, ak = (float(value) for value in rotation)
    if not all(math.isfinite(value) for value in (ai, aj, ak)):
        raise _error("NON_FINITE_ROTATION", "Euler rotation values must be finite numbers.")
    first_axis, parity, repetition, frame = _rotation_order(order)
    i = first_axis
    j = _NEXT_AXIS[i + parity]
    k = _NEXT_AXIS[i - parity + 1]
    if frame:
        ai, ak = ak, ai
    si, sj, sk = math.sin(ai), math.sin(aj), math.sin(ak)
    ci, cj, ck = math.cos(ai), math.cos(aj), math.cos(ak)
    cc, cs = ci * ck, ci * sk
    sc, ss = si * ck, si * sk
    matrix = [0.0] * 16
    matrix[15] = 1.0
    if repetition:
        matrix[i * 4 + i] = cj
        matrix[i * 4 + j] = sj * si
        matrix[i * 4 + k] = sj * ci
        matrix[j * 4 + i] = sj * sk
        matrix[j * 4 + j] = -cj * ss + cc
        matrix[j * 4 + k] = -cj * cs - sc
        matrix[k * 4 + i] = -sj * ck
        matrix[k * 4 + j] = cj * sc + cs
        matrix[k * 4 + k] = cj * cc - ss
    else:
        matrix[i * 4 + i] = cj * ck
        matrix[i * 4 + j] = sj * sc - cs
        matrix[i * 4 + k] = sj * cc + ss
        matrix[j * 4 + i] = cj * sk
        matrix[j * 4 + j] = sj * ss + cc
        matrix[j * 4 + k] = sj * cs - sc
        matrix[k * 4 + i] = -sj
        matrix[k * 4 + j] = cj * si
        matrix[k * 4 + k] = cj * ci
    return tuple(matrix)


def matrix_to_euler(matrix: Sequence[float], order: str = "xyz") -> Vector3:
    """Convert a rotation matrix to radians in the requested Maya-style order."""
    values = _coerce_matrix(matrix)
    first_axis, parity, repetition, frame = _rotation_order(order)
    i = first_axis
    j = _NEXT_AXIS[i + parity]
    k = _NEXT_AXIS[i - parity + 1]
    if repetition:
        sy = math.sqrt(
            values[i * 4 + j] ** 2 + values[i * 4 + k] ** 2
        )
        if sy > _EPSILON:
            ax = math.atan2(values[i * 4 + j], values[i * 4 + k])
            ay = math.atan2(sy, values[i * 4 + i])
            az = math.atan2(values[j * 4 + i], -values[k * 4 + i])
        else:
            ax = math.atan2(-values[j * 4 + k], values[j * 4 + j])
            ay = math.atan2(sy, values[i * 4 + i])
            az = 0.0
    else:
        cy = math.sqrt(
            values[i * 4 + i] ** 2 + values[j * 4 + i] ** 2
        )
        if cy > _EPSILON:
            ax = math.atan2(values[k * 4 + j], values[k * 4 + k])
            ay = math.atan2(-values[k * 4 + i], cy)
            az = math.atan2(values[j * 4 + i], values[i * 4 + i])
        else:
            ax = math.atan2(-values[j * 4 + k], values[j * 4 + j])
            ay = math.atan2(-values[k * 4 + i], cy)
            az = 0.0
    if frame:
        ax, az = az, ax
    return (ax, ay, az)
