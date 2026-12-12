"""Load and validate gateway.yaml and catalog.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

MASK_TYPES = {"email", "redact", "partial"}


@dataclass(frozen=True)
class Limits:
    max_rows: int = 200
    timeout_seconds: float = 10
    max_cell_chars: int = 500


@dataclass(frozen=True)
class GatewayConfig:
    backend: str = "duckdb"
    limits: Limits = field(default_factory=Limits)
    allowed_schemas: tuple[str, ...] = ("analytics",)
    masking: dict[str, str] = field(default_factory=dict)
    audit_path: Path = Path(".gateway/audit.jsonl")
    snowflake: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Catalog:
    tables: dict[str, dict]

    def search(self, term: str) -> list[dict]:
        """Return tables whose name, description or column text mentions the term."""
        needle = term.lower().strip()
        hits = []
        for name, meta in self.tables.items():
            columns = meta.get("columns", {})
            haystack = " ".join(
                [name, meta.get("description", "")] + [f"{col} {desc}" for col, desc in columns.items()]
            ).lower()
            if needle in haystack:
                matched = [c for c, d in columns.items() if needle in f"{c} {d}".lower()]
                hits.append(
                    {
                        "table": name,
                        "description": meta.get("description", ""),
                        "matching_columns": matched,
                    }
                )
        return hits


def load_config(path: str | Path) -> GatewayConfig:
    raw = yaml.safe_load(Path(path).read_text()) or {}
    limits = Limits(**(raw.get("limits") or {}))
    if limits.max_rows < 1 or limits.timeout_seconds <= 0:
        raise ValueError("limits.max_rows and limits.timeout_seconds must be positive")
    masking = raw.get("masking") or {}
    bad = {k: v for k, v in masking.items() if v not in MASK_TYPES or k.count(".") != 1}
    if bad:
        raise ValueError(f"Invalid masking rules: {bad}. Use table.column: one of {sorted(MASK_TYPES)}")
    backend = raw.get("backend", "duckdb")
    if backend not in {"duckdb", "snowflake"}:
        raise ValueError("backend must be duckdb or snowflake")
    return GatewayConfig(
        backend=backend,
        limits=limits,
        allowed_schemas=tuple(s.lower() for s in raw.get("allowed_schemas", ["analytics"])),
        masking=masking,
        audit_path=Path((raw.get("audit") or {}).get("path", ".gateway/audit.jsonl")),
        snowflake=raw.get("snowflake") or {},
    )


def load_catalog(path: str | Path) -> Catalog:
    raw = yaml.safe_load(Path(path).read_text()) or {}
    return Catalog(tables={k.lower(): v for k, v in (raw.get("tables") or {}).items()})
