from pathlib import Path

import pytest

from entity_matching.config import load_source_config


@pytest.fixture
def repository_root():
    return Path(__file__).resolve().parents[1]


@pytest.fixture
def source_config(repository_root):
    return load_source_config(repository_root / "configs/sources/tax_vthh.json")


@pytest.fixture
def fixture_paths(repository_root):
    fixture_root = repository_root / "tests/fixtures"
    return fixture_root / "tax_rows.json", fixture_root / "invoice_headers.json"
