"""Domain services: stateless operations that do not belong to a single entity."""

import re
from collections.abc import Iterable, Mapping

OTHER_CATEGORY = "Other"


class FoodCategoryClassifier:
    """Maps DataSF's free-text `fooditems` to a set of food categories.

    The keyword map is configuration, not code, so categories can be tuned without a
    release. Matching is case-insensitive, on whole words, and tolerates a plural "s" or
    "es" suffix ("taco" matches "Tacos", but "sub" does not match "subway"). A truck can
    belong to several categories; text that matches nothing is classified as "Other".
    """

    def __init__(self, keyword_map: Mapping[str, Iterable[str]]) -> None:
        if not keyword_map:
            raise ValueError("keyword_map must contain at least one category")
        self._patterns: dict[str, re.Pattern[str]] = {
            category: self._compile(category, keywords)
            for category, keywords in keyword_map.items()
        }

    @property
    def categories(self) -> list[str]:
        """Every category this classifier can return, including the fallback."""
        return [*self._patterns, OTHER_CATEGORY]

    def classify(self, food_items: str | None) -> frozenset[str]:
        text = food_items or ""
        matched = frozenset(
            category for category, pattern in self._patterns.items() if pattern.search(text)
        )
        return matched or frozenset({OTHER_CATEGORY})

    @staticmethod
    def _compile(category: str, keywords: Iterable[str]) -> re.Pattern[str]:
        alternatives = [
            r"\s+".join(re.escape(word) for word in keyword.split())
            for keyword in keywords
            if keyword.strip()
        ]
        if not alternatives:
            raise ValueError(f"category {category!r} has no keywords")
        # Longest first, so "hot dog" wins over a shorter overlapping keyword.
        alternatives.sort(key=len, reverse=True)
        return re.compile(rf"\b(?:{'|'.join(alternatives)})(?:s|es)?\b", re.IGNORECASE)
