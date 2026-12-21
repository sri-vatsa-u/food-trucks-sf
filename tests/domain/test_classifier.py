import pytest

from app.domain.services import OTHER_CATEGORY, FoodCategoryClassifier

KEYWORDS = {
    "Mexican & Latin": ["taco", "burrito", "mexican"],
    "Asian": ["fried rice", "rice bowl", "noodle"],
    "Burgers & Hot Dogs": ["hot dog", "burger"],
    "Sandwiches & Deli": ["sandwich", "sub"],
    "Snacks & Cold Truck": ["cold truck", "chips"],
}


@pytest.fixture
def classifier() -> FoodCategoryClassifier:
    return FoodCategoryClassifier(KEYWORDS)


def test_text_can_match_several_categories(classifier):
    assert classifier.classify("Tacos: Burritos: Hot Dogs") == {
        "Mexican & Latin",
        "Burgers & Hot Dogs",
    }


@pytest.mark.parametrize("text", ["Lemonade", "", None, "MFF - Do not approve without review"])
def test_unmatched_or_missing_text_is_other(classifier, text):
    assert classifier.classify(text) == {OTHER_CATEGORY}


def test_matching_ignores_case(classifier):
    assert classifier.classify("TACO TUESDAY") == {"Mexican & Latin"}


@pytest.mark.parametrize("text", ["tacos", "sandwiches", "noodles", "hot dogs", "burgers"])
def test_plural_forms_match(classifier, text):
    assert classifier.classify(text) != {OTHER_CATEGORY}


def test_keywords_match_whole_words_only(classifier):
    assert classifier.classify("Subway-style rolls") == {OTHER_CATEGORY}
    assert classifier.classify("Hot subs") == {"Sandwiches & Deli"}


def test_mexican_rice_is_not_asian(classifier):
    assert classifier.classify("Mexican rice and beans") == {"Mexican & Latin"}
    assert "Asian" in classifier.classify("Chinese fried rice")


def test_multi_word_keywords_tolerate_extra_whitespace(classifier):
    assert classifier.classify("COLD   TRUCK. Chips") == {"Snacks & Cold Truck"}


def test_categories_lists_fallback_last(classifier):
    assert classifier.categories == [*KEYWORDS, OTHER_CATEGORY]


def test_empty_keyword_map_is_rejected():
    with pytest.raises(ValueError):
        FoodCategoryClassifier({})


def test_category_without_keywords_is_rejected():
    with pytest.raises(ValueError):
        FoodCategoryClassifier({"Pizza": ["  "]})
