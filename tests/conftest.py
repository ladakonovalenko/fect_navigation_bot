from __future__ import annotations

from pathlib import Path

import pytest

from bot.data_loader import Dataset, load_dataset
from bot.search import SearchEngine

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def dataset() -> Dataset:
    return load_dataset(ROOT / "data" / "rooms.yaml", ROOT / "data" / "plan_coords.yaml", ROOT)


@pytest.fixture(scope="session")
def engine(dataset: Dataset) -> SearchEngine:
    return SearchEngine(dataset)
