import json
from pathlib import Path

from tools.root_grounding_spike import analyze_payload, candidate_sweep


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "grounding_spike.json"


def test_synthetic_grounding_spike_covers_root_only_cases() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    report = analyze_payload(payload)
    results = {item["name"]: item for item in report["results"]}

    assert set(results) == {
        "single_support",
        "double_support_close",
        "double_support_conflict",
        "false_contact",
        "support_switch",
    }
    assert all(item["penetration_frames"] == 0 for item in results.values())
    assert results["double_support_conflict"]["conflict_frames"] > 0
    assert results["false_contact"]["false_contact_frames"] > 0
    assert results["support_switch"]["support_switches"] > 0
    assert results["double_support_close"]["max_stable_support_residual"] < 0.01


def test_grounding_spike_reports_candidate_sensitivity_without_freezing_defaults() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    reports = candidate_sweep(payload)

    assert len(reports) == 3
    assert [
        report["parameters"]["min_duration_candidate"] for report in reports
    ] == [1, 2, 3]
    assert [
        report["parameters"]["smoothing_window_candidate"] for report in reports
    ] == [1, 3, 5]
