"""One-off Root-only grounding feasibility spike for V1-12A.

This module is deliberately a development experiment. V1-15 owns the production grounding API.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _stable_flags(
    values: list[float], ground_y: float, speed_threshold: float, duration: int
) -> list[bool]:
    contacts = [
        value <= ground_y + 0.1
        and (index == 0 or abs(value - values[index - 1]) <= speed_threshold)
        for index, value in enumerate(values)
    ]
    stable = [False] * len(values)
    for start in range(len(values)):
        if not contacts[start]:
            continue
        end = start
        while end < len(values) and contacts[end]:
            end += 1
        if end - start >= duration:
            stable[start:end] = [True] * (end - start)
    return stable


def analyze_scenario(
    scenario: dict[str, Any],
    *,
    ground_y: float = 0.0,
    speed_threshold: float = 0.05,
    min_duration: int = 2,
    conflict_threshold: float = 0.05,
    smoothing_window: int = 1,
) -> dict[str, Any]:
    """Return quantitative Root-only metrics for one synthetic or sampled trajectory."""
    if min_duration < 1 or smoothing_window < 1:
        raise ValueError("min_duration and smoothing_window must be positive integers")
    frames = list(scenario["frames"])
    left_values = [float(item["left_y"]) for item in frames]
    right_values = [float(item["right_y"]) for item in frames]
    left_stable = _stable_flags(left_values, ground_y, speed_threshold, min_duration)
    right_stable = _stable_flags(right_values, ground_y, speed_threshold, min_duration)
    raw_corrections = [
        max(0.0, ground_y - min(left_values[index], right_values[index]))
        for index in range(len(frames))
    ]
    corrections = []
    for index, correction in enumerate(raw_corrections):
        start = max(0, index - smoothing_window + 1)
        average = sum(raw_corrections[start : index + 1]) / (index - start + 1)
        corrections.append(max(correction, average))
    penetration_frames = 0
    conflict_frames = 0
    support_frames = 0
    false_contact_frames = 0
    support_names: list[str | None] = []
    support_residuals: list[float] = []
    for index, item in enumerate(frames):
        left_y = left_values[index]
        right_y = right_values[index]
        correction = corrections[index]
        corrected = (left_y + correction, right_y + correction)
        penetration_frames += sum(value < ground_y - 1e-9 for value in corrected)
        stable = (left_stable[index], right_stable[index])
        if stable[0] and stable[1]:
            if abs(left_y - right_y) > conflict_threshold:
                conflict_frames += 1
                support = "left" if left_y <= right_y else "right"
            else:
                support = "left+right"
                support_residuals.append(max(corrected) - ground_y)
        elif stable[0] or stable[1]:
            support = "left" if stable[0] else "right"
        else:
            support = None
            if (left_y <= ground_y + 0.1) or (right_y <= ground_y + 0.1):
                false_contact_frames += 1
        support_names.append(support)
        if support is not None:
            support_frames += 1
            if support == "left":
                support_residuals.append(corrected[0] - ground_y)
            elif support == "right":
                support_residuals.append(corrected[1] - ground_y)
    switches = 0
    previous_support: str | None = None
    for support in support_names:
        if support is not None and previous_support is not None and support != previous_support:
            switches += 1
        if support is not None:
            previous_support = support
    correction_jumps = [
        abs(second - first) for first, second in zip(corrections, corrections[1:])
    ]
    return {
        "name": scenario.get("name", "unnamed"),
        "frame_count": len(frames),
        "penetration_frames": penetration_frames,
        "conflict_frames": conflict_frames,
        "support_frames": support_frames,
        "false_contact_frames": false_contact_frames,
        "support_switches": switches,
        "max_stable_support_residual": max(support_residuals, default=0.0),
        "max_root_correction_jump": max(correction_jumps, default=0.0),
        "corrections": corrections,
        "support_names": support_names,
    }


def analyze_payload(
    payload: dict[str, Any],
    *,
    speed_threshold: float = 0.05,
    min_duration: int = 2,
    conflict_threshold: float = 0.05,
    smoothing_window: int = 3,
) -> dict[str, Any]:
    """Analyze all scenarios with explicitly labeled candidate, non-final parameters."""
    results = [
        analyze_scenario(
            scenario,
            ground_y=float(payload.get("ground_y", 0.0)),
            speed_threshold=speed_threshold,
            min_duration=min_duration,
            conflict_threshold=conflict_threshold,
            smoothing_window=smoothing_window,
        )
        for scenario in payload["scenarios"]
    ]
    return {
        "parameters": {
            "speed_threshold_candidate": speed_threshold,
            "min_duration_candidate": min_duration,
            "conflict_threshold_candidate": conflict_threshold,
            "smoothing_window_candidate": smoothing_window,
        },
        "results": results,
    }


def candidate_sweep(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Run a small sensitivity sweep without selecting a production default."""
    candidates = ((0.01, 1, 0.01, 1), (0.05, 2, 0.05, 3), (0.1, 3, 0.1, 5))
    return [
        analyze_payload(
            payload,
            speed_threshold=speed_threshold,
            min_duration=min_duration,
            conflict_threshold=conflict_threshold,
            smoothing_window=smoothing_window,
        )
        for speed_threshold, min_duration, conflict_threshold, smoothing_window in candidates
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    payload = json.loads(args.fixture.read_text(encoding="utf-8"))
    report = {
        "selected_candidate": analyze_payload(payload),
        "sensitivity": candidate_sweep(payload),
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
