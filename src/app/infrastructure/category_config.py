"""Loads the food category keyword map from its JSON configuration file."""

import json
from pathlib import Path


class CategoryConfigError(Exception):
    """The category configuration file is missing or malformed."""


def load_category_map(path: Path) -> dict[str, list[str]]:
    """Read and validate `{"Category name": ["keyword", ...], ...}`.

    Fails fast at startup: a broken classification config should stop a deploy, not
    silently put every truck into "Other".
    """
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CategoryConfigError(f"category config not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise CategoryConfigError(f"category config is not valid JSON: {exc}") from exc

    if not isinstance(raw, dict) or not raw:
        raise CategoryConfigError("category config must be a non-empty JSON object")

    category_map: dict[str, list[str]] = {}
    for category, keywords in raw.items():
        if not isinstance(keywords, list) or not keywords:
            raise CategoryConfigError(f"category {category!r} must have a non-empty keyword list")
        if not all(isinstance(keyword, str) and keyword.strip() for keyword in keywords):
            raise CategoryConfigError(f"category {category!r} has a blank or non-string keyword")
        category_map[category] = [keyword.strip().lower() for keyword in keywords]
    return category_map
