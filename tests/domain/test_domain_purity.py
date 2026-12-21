"""Architecture guard: the domain layer must not depend on frameworks or outer layers.

Clean Architecture's dependency rule says dependencies point inward. If someone imports
FastAPI or httpx into the domain, this test fails before the change can be merged.
"""

import ast
from pathlib import Path

import pytest

DOMAIN_DIR = Path(__file__).resolve().parents[2] / "src" / "app" / "domain"

FORBIDDEN_PREFIXES = (
    "fastapi",
    "starlette",
    "pydantic",
    "pydantic_settings",
    "httpx",
    "uvicorn",
    "app.application",
    "app.infrastructure",
    "app.api",
    "app.config",
    "app.main",
)


def imported_modules(source: str) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def is_forbidden(module: str) -> bool:
    return any(module == prefix or module.startswith(f"{prefix}.") for prefix in FORBIDDEN_PREFIXES)


DOMAIN_FILES = sorted(DOMAIN_DIR.glob("*.py"))


def test_domain_package_has_modules():
    assert DOMAIN_FILES, f"no domain modules found in {DOMAIN_DIR}"


@pytest.mark.parametrize("path", DOMAIN_FILES, ids=lambda path: path.name)
def test_domain_module_imports_nothing_forbidden(path: Path):
    forbidden = sorted(m for m in imported_modules(path.read_text("utf-8")) if is_forbidden(m))

    assert not forbidden, f"{path.name} imports {forbidden}"


def test_guard_detects_a_violation():
    source = "import httpx\nfrom fastapi import FastAPI\nfrom app.domain.model import GeoPoint\n"

    assert sorted(m for m in imported_modules(source) if is_forbidden(m)) == ["fastapi", "httpx"]
