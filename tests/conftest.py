"""Shared paths for scaffold and future fixture-based tests."""

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def skeleton_fixture_dir(project_root: Path) -> Path:
    return project_root / "tests" / "fixtures" / "skeletons"

