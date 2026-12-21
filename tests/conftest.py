import json
from pathlib import Path

import pytest

from app.domain.services import FoodCategoryClassifier
from app.infrastructure.category_config import load_category_map

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session")
def classifier() -> FoodCategoryClassifier:
    """Classifier built from the real category config shipped with the app."""
    return FoodCategoryClassifier(load_category_map(ROOT / "config" / "food_categories.json"))


@pytest.fixture
def datasf_rows() -> list[dict]:
    """21 real rows captured from the DataSF API, chosen to cover its data quirks."""
    return json.loads((FIXTURES / "datasf_sample.json").read_text(encoding="utf-8"))
