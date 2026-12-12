from dataclasses import replace
from pathlib import Path

import pytest

from lakehouse_gateway.backends import DuckDBBackend
from lakehouse_gateway.config import load_catalog, load_config

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config(tmp_path):
    return replace(load_config(ROOT / "gateway.yaml"), audit_path=tmp_path / "audit.jsonl")


@pytest.fixture
def catalog():
    return load_catalog(ROOT / "catalog.yaml")


@pytest.fixture
def backend(config):
    return DuckDBBackend(config)
