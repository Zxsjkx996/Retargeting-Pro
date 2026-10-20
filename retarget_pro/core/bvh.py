"""Standard-library BVH hierarchy and motion parser."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import math3d
from .types import Diagnostic, ReferencePose


SUPPORTED_CHANNELS = {
    "Xposition",
    "Yposition",
    "Zposition",
    "Xrotation",
    "Yrotation",
    "Zrotation",
}


class BvhError(ValueError):
    """Raised when a BVH file violates the supported hierarchy or motion grammar."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.message)


def _error(code: str, message: str, line: int | None = None, field: str | None = None, **details: Any) -> BvhError:
    if line is not None:
        details["line"] = line
    if field is not None:
        details["field"] = field
    return BvhError(Diagnostic.blocking(code, message, details))


Vector3 = tuple[float, float, float]


@dataclass(frozen=True)
class BvhJoint:
    """One BVH joint and its channel order."""

    name: str
    parent: str | None
    offset: Vector3
    channels: tuple[str, ...]
    children: tuple[str, ...] = ()

    @property
    def is_root(self) -> bool:
        """Return whether the joint is the hierarchy root."""
        return self.parent is None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible joint description."""
        return {
            "name": self.name,
            "parent": self.parent,
            "offset": list(self.offset),
            "channels": list(self.channels),
            "children": list(self.children),
        }


@dataclass(frozen=True)
class BvhDocument:
    """Parsed BVH hierarchy, rest pose, and motion samples."""

    root_name: str
    joints: tuple[BvhJoint, ...]
    frame_time: float
    motion: tuple[tuple[float, ...], ...]

    def __post_init__(self) -> None:
        if not self.joints:
            raise ValueError("joints must not be empty")
        if self.joints[0].name != self.root_name or self.joints[0].parent is not None:
            raise ValueError("root_name must identify the first top-level joint")
        if not math.isfinite(float(self.frame_time)) or self.frame_time <= 0.0:
            raise ValueError("frame_time must be positive and finite")
        channel_count = sum(len(joint.channels) for joint in self.joints)
        if any(len(frame) != channel_count for frame in self.motion):
            raise ValueError("motion rows must match the total channel count")

    @property
    def frame_count(self) -> int:
        """Return the number of motion frames."""
        return len(self.motion)

    @property
    def fps(self) -> float:
        """Return the source motion frame rate."""
        return 1.0 / self.frame_time

    @property
    def channel_count(self) -> int:
        """Return the total channels in one motion row."""
        return sum(len(joint.channels) for joint in self.joints)

    @property
    def rest_positions(self) -> dict[str, Vector3]:
        """Return world-space rest positions accumulated from hierarchy offsets."""
        positions: dict[str, Vector3] = {}
        for joint in self.joints:
            if joint.parent is None:
                positions[joint.name] = joint.offset
            else:
                parent = positions[joint.parent]
                positions[joint.name] = tuple(parent[index] + joint.offset[index] for index in range(3))  # type: ignore[assignment]
        return positions

    @property
    def rest_pose(self) -> ReferencePose:
        """Return the BVH rest pose as a core reference-pose candidate."""
        return ReferencePose(
            frame=1,
            matrices={name: math3d.translation_matrix(position) for name, position in self.rest_positions.items()},
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible BVH document summary."""
        return {
            "root_name": self.root_name,
            "joints": [joint.to_dict() for joint in self.joints],
            "frame_time": self.frame_time,
            "fps": self.fps,
            "frame_count": self.frame_count,
            "channel_count": self.channel_count,
            "motion": [list(frame) for frame in self.motion],
        }


class _Parser:
    def __init__(self, text: str) -> None:
        self.lines = text.splitlines()
        self.index = 0
        self.joints: list[BvhJoint] = []
        self.channel_count = 0

    def _next(self) -> tuple[int, str]:
        while self.index < len(self.lines):
            line_number = self.index + 1
            value = self.lines[self.index].strip()
            self.index += 1
            if value:
                return line_number, value
        raise _error("BVH_UNEXPECTED_EOF", "BVH ended before the required section was complete.", self.index)

    def _expect(self, expected: str, field: str | None = None) -> tuple[int, str]:
        line, value = self._next()
        if value != expected:
            raise _error("BVH_SYNTAX_INVALID", f"Expected '{expected}'.", line, field, actual=value)
        return line, value

    def _parse_float_values(self, value: str, count: int, line: int, field: str) -> tuple[float, ...]:
        parts = value.split()
        if len(parts) != count:
            raise _error("BVH_FIELD_INVALID", f"{field} must contain {count} values.", line, field, actual=value)
        try:
            numbers = tuple(float(item) for item in parts)
        except ValueError as exc:
            raise _error("BVH_FIELD_INVALID", f"{field} contains a non-numeric value.", line, field) from exc
        if not all(math.isfinite(item) for item in numbers):
            raise _error("BVH_FIELD_INVALID", f"{field} contains a non-finite value.", line, field)
        return numbers

    def _parse_joint(self, kind: str, name: str, parent: str | None) -> tuple[str, ...]:
        if any(joint.name == name for joint in self.joints):
            raise _error("BVH_DUPLICATE_JOINT", "BVH joint names must be unique.", self.index, "joint", name=name)
        line, brace = self._next()
        if brace != "{":
            raise _error("BVH_SYNTAX_INVALID", "Expected '{' after a joint declaration.", line, "joint")
        offset_line, offset_value = self._next()
        if not offset_value.startswith("OFFSET "):
            raise _error("BVH_FIELD_INVALID", "Joint must declare OFFSET before CHANNELS.", offset_line, "OFFSET")
        offset = self._parse_float_values(offset_value[7:], 3, offset_line, "OFFSET")
        channels_line, channels_value = self._next()
        parts = channels_value.split()
        if len(parts) < 2 or parts[0] != "CHANNELS":
            raise _error("BVH_FIELD_INVALID", "Joint must declare CHANNELS.", channels_line, "CHANNELS")
        try:
            channel_count = int(parts[1])
        except ValueError as exc:
            raise _error("BVH_FIELD_INVALID", "CHANNELS count must be an integer.", channels_line, "CHANNELS") from exc
        channels = tuple(parts[2:])
        if channel_count != len(channels) or any(channel not in SUPPORTED_CHANNELS for channel in channels):
            raise _error("BVH_CHANNEL_UNSUPPORTED", "BVH contains an unsupported or mismatched channel list.", channels_line, "CHANNELS", channels=list(channels))
        joint_index = len(self.joints)
        self.joints.append(BvhJoint(name, parent, offset, channels))
        self.channel_count += channel_count
        children: list[str] = []
        while True:
            child_line, child_value = self._next()
            parts = child_value.split(maxsplit=1)
            if child_value == "}":
                break
            if parts[0] == "JOINT" and len(parts) == 2:
                children.append(parts[1])
                self._parse_joint("JOINT", parts[1], name)
            elif child_value == "End Site":
                self._parse_end_site(child_line)
            else:
                raise _error("BVH_SYNTAX_INVALID", "Expected JOINT, End Site, or closing brace.", child_line, "hierarchy", actual=child_value)
        self.joints[joint_index] = BvhJoint(name, parent, offset, channels, tuple(children))
        return tuple(children)

    def _parse_end_site(self, line: int) -> None:
        brace_line, brace = self._next()
        if brace != "{":
            raise _error("BVH_SYNTAX_INVALID", "Expected '{' after End Site.", brace_line, "End Site")
        offset_line, offset_value = self._next()
        if not offset_value.startswith("OFFSET "):
            raise _error("BVH_FIELD_INVALID", "End Site must declare OFFSET.", offset_line, "OFFSET")
        self._parse_float_values(offset_value[7:], 3, offset_line, "OFFSET")
        close_line, close = self._next()
        if close != "}":
            raise _error("BVH_SYNTAX_INVALID", "Expected closing brace for End Site.", close_line, "End Site")

    def parse(self) -> BvhDocument:
        self._expect("HIERARCHY", "HIERARCHY")
        root_line, root_value = self._next()
        root_parts = root_value.split(maxsplit=1)
        if len(root_parts) != 2 or root_parts[0] != "ROOT":
            raise _error("BVH_SYNTAX_INVALID", "HIERARCHY must begin with ROOT.", root_line, "ROOT")
        self._parse_joint("ROOT", root_parts[1], None)
        motion_line, motion_value = self._next()
        if motion_value != "MOTION":
            raise _error("BVH_SYNTAX_INVALID", "Expected MOTION after hierarchy.", motion_line, "MOTION")
        frames_line, frames_value = self._next()
        if not frames_value.startswith("Frames:"):
            raise _error("BVH_FIELD_INVALID", "MOTION must declare Frames.", frames_line, "Frames")
        try:
            frame_count = int(frames_value.split(":", 1)[1].strip())
        except ValueError as exc:
            raise _error("BVH_FIELD_INVALID", "Frames count must be an integer.", frames_line, "Frames") from exc
        if frame_count < 1:
            raise _error("BVH_FIELD_INVALID", "Frames count must be positive.", frames_line, "Frames")
        time_line, time_value = self._next()
        if not time_value.lower().startswith("frame time:"):
            raise _error("BVH_FIELD_INVALID", "MOTION must declare Frame Time.", time_line, "Frame Time")
        try:
            frame_time = float(time_value.split(":", 1)[1].strip())
        except ValueError as exc:
            raise _error("BVH_FIELD_INVALID", "Frame Time must be numeric.", time_line, "Frame Time") from exc
        if not math.isfinite(frame_time) or frame_time <= 0.0:
            raise _error("BVH_FIELD_INVALID", "Frame Time must be positive and finite.", time_line, "Frame Time")
        motion: list[tuple[float, ...]] = []
        for frame_index in range(frame_count):
            line, value = self._next()
            motion_values = self._parse_float_values(value, self.channel_count, line, f"motion frame {frame_index + 1}")
            motion.append(motion_values)
        if any(line.strip() for line in self.lines[self.index:]):
            raise _error("BVH_MOTION_EXTRA_DATA", "BVH contains data after the declared motion frames.", self.index + 1, "motion")
        return BvhDocument(self.joints[0].name, tuple(self.joints), frame_time, tuple(motion))


def parse_bvh_text(text: str) -> BvhDocument:
    """Parse BVH text using only the Python standard library."""
    if not isinstance(text, str) or not text.strip():
        raise _error("BVH_EMPTY", "BVH text is empty.")
    return _Parser(text).parse()


def load_bvh(path: str | Path) -> BvhDocument:
    """Read and parse a UTF-8 BVH file with a stable file diagnostic."""
    source = Path(path)
    if source.suffix.lower() != ".bvh":
        raise _error("UNSUPPORTED_FILE_TYPE", "Only .bvh files are supported.", field="path", path=str(source))
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise _error("BVH_FILE_READ_FAILED", "BVH file could not be read.", path=str(source), reason=str(exc)) from exc
    try:
        return parse_bvh_text(text)
    except BvhError as exc:
        details = dict(exc.diagnostic.details)
        details["path"] = str(source)
        raise BvhError(Diagnostic.blocking(exc.diagnostic.code, exc.diagnostic.message, details)) from exc
