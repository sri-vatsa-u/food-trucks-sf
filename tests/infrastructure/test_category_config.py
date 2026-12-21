import json
from pathlib import Path

import pytest

from app.domain.services import OTHER_CATEGORY, FoodCategoryClassifier
from app.infrastructure.category_config import CategoryConfigError, load_category_map

REAL_CONFIG = Path(__file__).resolve().parents[2] / "config" / "food_categories.json"


def write_config(tmp_path: Path, content: str) -> Path:
    path = tmp_path / "categories.json"
    path.write_text(content, encoding="utf-8")
    return path


def test_loads_and_normalises_keywords(tmp_path):
    path = write_config(tmp_path, json.dumps({"Pizza": [" Pizza ", "CALZONE"]}))

    assert load_category_map(path) == {"Pizza": ["pizza", "calzone"]}


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        "{}",
        json.dumps({"Pizza": []}),
        json.dumps({"Pizza": "pizza"}),
        json.dumps({"Pizza": ["pizza", 42]}),
        json.dumps({"Pizza": ["pizza", " "]}),
    ],
)
def test_malformed_config_is_rejected(tmp_path, content):
    with pytest.raises(CategoryConfigError):
        load_category_map(write_config(tmp_path, content))


def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(CategoryConfigError):
        load_category_map(tmp_path / "missing.json")


@pytest.mark.parametrize(
    ("food_items", "expected"),
    [
        ("Tacos: Burritos: Quesadillas: Tortas", {"Mexican & Latin"}),
        ("Gyro; Chicken over rice; Gyro over rice;", {"Middle Eastern & Mediterranean"}),
        ("Chicken Tikka Masala: Mango Lassi", {"Indian & South Asian"}),
        ("Bonito Poke Bowls & Various Drinks", {"Asian"}),
        ("Mexican food: rice pudding", {"Mexican & Latin", "Desserts & Sweets"}),
        ("Hot dogs: bacon wrap hot dogs: chicken burgers", {"Burgers & Hot Dogs"}),
        ("South American/Peruvian food", {"Mexican & Latin"}),
        ("MFF - Do not approve without review.", {OTHER_CATEGORY}),
    ],
)
def test_real_config_classifies_real_food_items(food_items, expected):
    classifier = FoodCategoryClassifier(load_category_map(REAL_CONFIG))

    assert classifier.classify(food_items) == expected


def test_real_config_recognises_cold_trucks():
    classifier = FoodCategoryClassifier(load_category_map(REAL_CONFIG))

    assert "Snacks & Cold Truck" in classifier.classify("COLD TRUCK. Deli: bbq chicken skewer")
