from __future__ import annotations

from pathlib import Path

import pytest

from bot.data_loader import Dataset, load_dataset
from bot.search import SearchEngine

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def dataset() -> Dataset:
    d = ROOT / "data"
    return load_dataset(d / "rooms.yaml", d / "plan_coords.yaml", ROOT, zones_path=d / "plan_zones.yaml")


@pytest.fixture(scope="session")
def engine(dataset: Dataset) -> SearchEngine:
    return SearchEngine(dataset)
