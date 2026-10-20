"""Pure T/A reference-pose candidate scoring for sampled animation frames."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .types import Diagnostic


Vector3 = tuple[float, float, float]
POSE_JOINTS = (
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "right_elbow",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
)
_SIDES = ("left", "right")
_POSE_TYPES = ("T", "A")
_EPSILON = 1e-9


def _vector3(value: Sequence[float], field_name: str) -> Vector3:
    """Validate and normalize one finite 3D position."""
    try:
        if len(value) != 3:
            raise ValueError
        result = tuple(float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must contain 3 numeric values") from exc
    if not all(math.isfinite(item) for item in result):
        raise ValueError(f"{field_name} values must be finite")
    return result  # type: ignore[return-value]


def _normalize(vector: Vector3) -> Vector3 | None:
    length = math.sqrt(sum(item * item for item in vector))
    if length <= _EPSILON:
        return None
    return tuple(item / length for item in vector)  # type: ignore[return-value]


def _dot(left: Vector3, right: Vector3) -> float:
    return sum(a * b for a, b in zip(left, right))


def _direction_score(actual: Vector3, expected: Vector3) -> float | None:
    normalized = _normalize(actual)
    if normalized is None:
        return None
    cosine = max(-1.0, min(1.0, _dot(normalized, expected)))
    angle = math.acos(cosine)
    return max(0.0, min(1.0, 1.0 - angle / (math.pi * 0.5)))


@dataclass(frozen=True)
class PoseFrame:
    """World-space joint positions sampled at one integer animation frame."""

    frame: int
    positions: Mapping[str, Vector3]

    def __post_init__(self) -> None:
        if isinstance(self.frame, bool) or int(self.frame) != self.frame:
            raise ValueError("frame must be an integer")
        object.__setattr__(self, "frame", int(self.frame))
        if not isinstance(self.positions, Mapping):
            raise TypeError("positions must be a mapping")
        normalized: dict[str, Vector3] = {}
        for name, position in self.positions.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("position names must be non-empty strings")
            normalized[name] = _vector3(position, f"position[{name}]")
        object.__setattr__(self, "positions", normalized)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible sampled pose frame."""
        return {
            "frame": self.frame,
            "positions": {name: list(self.positions[name]) for name in sorted(self.positions)},
        }


@dataclass(frozen=True)
class PoseCandidate:
    """One recommended frame for either the T or A reference pose."""

    frame: int
    pose_type: str
    score: float
    confidence: float
    arm_score: float
    leg_score: float

    def __post_init__(self) -> None:
        if isinstance(self.frame, bool) or int(self.frame) != self.frame:
            raise ValueError("frame must be an integer")
        if self.pose_type not in _POSE_TYPES:
            raise ValueError("pose_type must be T or A")
        for field_name in ("score", "confidence", "arm_score", "leg_score"):
            value = float(getattr(self, field_name))
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"{field_name} must be between 0 and 1")
            object.__setattr__(self, field_name, value)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible pose candidate."""
        return {
            "frame": self.frame,
            "pose_type": self.pose_type,
            "score": self.score,
            "confidence": self.confidence,
            "arm_score": self.arm_score,
            "leg_score": self.leg_score,
        }


@dataclass(frozen=True)
class PoseCandidateResult:
    """Stable candidate list and non-blocking diagnostics for a frame scan."""

    candidates: tuple[PoseCandidate, ...]
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if any(not isinstance(item, PoseCandidate) for item in self.candidates):
            raise TypeError("candidates must contain PoseCandidate values")
        if any(not isinstance(item, Diagnostic) for item in self.diagnostics):
            raise TypeError("diagnostics must contain Diagnostic values")

    def for_pose(self, pose_type: str) -> tuple[PoseCandidate, ...]:
        """Return candidates for one pose type in stable ranking order."""
        if pose_type not in _POSE_TYPES:
            raise ValueError("pose_type must be T or A")
        return tuple(item for item in self.candidates if item.pose_type == pose_type)

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible candidate result."""
        return {
            "candidates": [item.to_dict() for item in self.candidates],
            "diagnostics": [item.to_dict() for item in self.diagnostics],
        }


def _coerce_frame(value: PoseFrame | Mapping[str, Any]) -> PoseFrame:
    if isinstance(value, PoseFrame):
        return value
    if not isinstance(value, Mapping):
        raise ValueError("pose frames must be PoseFrame values or mappings")
    try:
        return PoseFrame(frame=value["frame"], positions=value["positions"])
    except KeyError as exc:
        raise ValueError(f"pose frame is missing {exc.args[0]}") from exc


def _expected_arm(pose_type: str, side: str) -> Vector3:
    sign = -1.0 if side == "left" else 1.0
    if pose_type == "T":
        return (sign, 0.0, 0.0)
    diagonal = math.sqrt(0.5)
    return (sign * diagonal, -diagonal, 0.0)


def _score_frame(frame: PoseFrame, pose_type: str) -> PoseCandidate | None:
    arm_scores: list[float] = []
    leg_scores: list[float] = []
    for side in _SIDES:
        shoulder = frame.positions.get(f"{side}_shoulder")
        elbow = frame.positions.get(f"{side}_elbow")
        hip = frame.positions.get(f"{side}_hip")
        knee = frame.positions.get(f"{side}_knee")
        if shoulder is None or elbow is None or hip is None or knee is None:
            return None
        arm_score = _direction_score(
            tuple(elbow[index] - shoulder[index] for index in range(3)),
            _expected_arm(pose_type, side),
        )
        leg_score = _direction_score(
            tuple(knee[index] - hip[index] for index in range(3)),
            (0.0, -1.0, 0.0),
        )
        if arm_score is None or leg_score is None:
            return None
        arm_scores.append(arm_score)
        leg_scores.append(leg_score)
    arm_average = sum(arm_scores) / len(arm_scores)
    leg_average = sum(leg_scores) / len(leg_scores)
    score = 0.7 * arm_average + 0.3 * leg_average
    return PoseCandidate(
        frame=frame.frame,
        pose_type=pose_type,
        score=score,
        confidence=score,
        arm_score=arm_average,
        leg_score=leg_average,
    )


def find_reference_pose_candidates(
    frames: Iterable[PoseFrame | Mapping[str, Any]],
    *,
    top_n: int = 3,
    minimum_score: float = 0.75,
) -> PoseCandidateResult:
    """Recommend high-scoring T/A frames without changing caller-owned input."""
    if isinstance(top_n, bool) or top_n < 1 or int(top_n) != top_n:
        raise ValueError("top_n must be a positive integer")
    if not math.isfinite(float(minimum_score)) or not 0.0 <= minimum_score <= 1.0:
        raise ValueError("minimum_score must be between 0 and 1")
    diagnostics: list[Diagnostic] = []
    normalized: list[PoseFrame] = []
    for index, value in enumerate(frames):
        try:
            normalized.append(_coerce_frame(value))
        except (TypeError, ValueError) as exc:
            diagnostics.append(
                Diagnostic.warning(
                    "REFERENCE_POSE_FRAME_INVALID",
                    "A sampled frame was skipped because its pose data is invalid.",
                    {"index": index, "reason": str(exc)},
                )
            )
    normalized.sort(key=lambda item: item.frame)
    if len({item.frame for item in normalized}) != len(normalized):
        diagnostics.append(
            Diagnostic.warning(
                "REFERENCE_POSE_DUPLICATE_FRAME",
                "Duplicate frame numbers were skipped from candidate scoring.",
            )
        )
        unique: dict[int, PoseFrame] = {}
        for item in normalized:
            unique.setdefault(item.frame, item)
        normalized = list(unique.values())

    candidates: list[PoseCandidate] = []
    incomplete_frames = 0
    for frame in normalized:
        frame_candidates = [_score_frame(frame, pose_type) for pose_type in _POSE_TYPES]
        if all(candidate is None for candidate in frame_candidates):
            incomplete_frames += 1
            continue
        candidates.extend(
            candidate
            for candidate in frame_candidates
            if candidate is not None and candidate.score >= minimum_score
        )
    if incomplete_frames:
        diagnostics.append(
            Diagnostic.warning(
                "REFERENCE_POSE_JOINTS_MISSING",
                "Some frames lacked one or more shoulder, elbow, hip, or knee joints.",
                {"frame_count": incomplete_frames, "required_joints": list(POSE_JOINTS)},
            )
        )
    ranked: list[PoseCandidate] = []
    for pose_type in _POSE_TYPES:
        ranked.extend(
            sorted(
                (candidate for candidate in candidates if candidate.pose_type == pose_type),
                key=lambda candidate: (-candidate.score, candidate.frame),
            )[: int(top_n)]
        )
    if not ranked:
        diagnostics.append(
            Diagnostic.warning(
                "REFERENCE_POSE_NO_CANDIDATE",
                "No sampled frame reached the configured T/A pose score threshold.",
                {"minimum_score": minimum_score},
            )
        )
    return PoseCandidateResult(candidates=tuple(ranked), diagnostics=tuple(diagnostics))
