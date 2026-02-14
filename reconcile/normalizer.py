"""Normalizer for transforming data into canonical form before comparison."""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import pandas as pd

from reconcile.config import NormalizationRule
from reconcile.data_comparator import UUIDValidationFailure

_UUID_REGEX = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _pascal_to_snake(name: str) -> str:
    """Convert a PascalCase (or camelCase) name to snake_case.

    Inserts an underscore before each uppercase letter that follows a lowercase
    letter or before a trailing uppercase letter in a run of capitals
    (e.g. "WorkerID" -> "worker_id").
    """
    # Insert underscore between a lowercase/digit and an uppercase letter
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    # Insert underscore between consecutive uppercase letters followed by lowercase
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
    return s.lower()


class Normalizer:
    """Applies configurable normalization rules to DataFrames."""

    def __init__(self, rules: list[NormalizationRule]) -> None:
        self.rules = rules

    def normalize(self, df: pd.DataFrame, is_source: bool = True) -> pd.DataFrame:
        """Apply all enabled normalization rules to *df* in order."""
        result = df.copy()
        for rule in self.rules:
            if not rule.enabled:
                continue
            if rule.name == "rename_columns":
                result = self.rename_columns_to_snake_case(result)
            elif rule.name == "lowercase_uuids":
                uuid_columns = rule.params.get("uuid_columns", [])
                result = self.lowercase_uuids(result, uuid_columns)
            elif rule.name == "coalesce_nulls":
                result = self.coalesce_nulls(result)
        return result

    def rename_columns_to_snake_case(self, df: pd.DataFrame) -> pd.DataFrame:
        """Convert PascalCase column names to snake_case."""
        return df.rename(columns={col: _pascal_to_snake(col) for col in df.columns})

    def lowercase_uuids(self, df: pd.DataFrame, uuid_columns: list[str]) -> pd.DataFrame:
        """Convert UUID column values to lowercase."""
        result = df.copy()
        for col in uuid_columns:
            if col in result.columns:
                result[col] = result[col].astype(str).str.lower()
        return result

    def coalesce_nulls(self, df: pd.DataFrame) -> pd.DataFrame:
        """Convert 'NULL' strings, empty strings, and whitespace-only to NaN."""
        result = df.copy()
        for col in result.columns:
            if result[col].dtype == object:
                mask = result[col].apply(
                    lambda v: isinstance(v, str) and (v == "NULL" or v.strip() == "")
                )
                result.loc[mask, col] = np.nan
        return result

    def validate_uuids(
        self, df: pd.DataFrame, uuid_columns: list[str], join_key: str
    ) -> list[UUIDValidationFailure]:
        """Validate UUID format for specified columns.

        Checks each non-null value against the 8-4-4-4-12 hex pattern.
        Returns a list of failures with row_id, column, value, and reason.
        """
        failures: list[UUIDValidationFailure] = []
        for col in uuid_columns:
            if col not in df.columns:
                continue
            for _, row in df.iterrows():
                val = row[col]
                if pd.isna(val):
                    continue
                val_str = str(val).strip()
                if not val_str:
                    continue
                row_id = row.get(join_key, None)
                # Check length first
                if len(val_str) != 36:
                    failures.append(UUIDValidationFailure(
                        row_id=row_id, column=col, value=val_str, reason="invalid_length",
                    ))
                    continue
                # Check format (8-4-4-4-12 with hyphens)
                if not _UUID_REGEX.match(val_str):
                    # Determine if it's non-hex chars or structural issue
                    segments = val_str.split("-")
                    if len(segments) != 5:
                        failures.append(UUIDValidationFailure(
                            row_id=row_id, column=col, value=val_str, reason="invalid_format",
                        ))
                    else:
                        has_non_hex = any(
                            not all(c in "0123456789abcdefABCDEF" for c in seg)
                            for seg in segments
                        )
                        if has_non_hex:
                            failures.append(UUIDValidationFailure(
                                row_id=row_id, column=col, value=val_str, reason="non_hex_characters",
                            ))
                        else:
                            failures.append(UUIDValidationFailure(
                                row_id=row_id, column=col, value=val_str, reason="invalid_format",
                            ))
        return failures

    def detect_intra_null_inconsistency(
        self, df: pd.DataFrame, join_key: str
    ) -> list[dict]:
        """Detect fields where multiple NULL representations coexist in the same column.

        Checks for combinations of: empty string, "NULL" string, whitespace-only.
        Returns list of dicts: {dataset, field, representations: {repr_type: [row_ids]}}.
        """
        inconsistencies: list[dict] = []
        for col in df.columns:
            if col == join_key or df[col].dtype != object:
                continue
            repr_map: dict[str, list[Any]] = {}
            for _, row in df.iterrows():
                val = row[col]
                row_id = row.get(join_key, None)
                if pd.isna(val):
                    continue
                if not isinstance(val, str):
                    continue
                if val == "NULL":
                    repr_map.setdefault("NULL_string", []).append(row_id)
                elif val.strip() == "":
                    repr_map.setdefault("empty_string", []).append(row_id)
            if len(repr_map) > 1:
                inconsistencies.append({
                    "field": col,
                    "representations": repr_map,
                })
        return inconsistencies

    def validate_patterns(
        self, df: pd.DataFrame, pattern_rules: list[dict], join_key: str
    ) -> list[dict]:
        """Validate field values against configured patterns.

        Each rule dict has: column, type ("date"|"numeric"|"pattern"), pattern (optional regex).
        Returns list of violation dicts: {row_id, column, value, expected_pattern}.
        """
        violations: list[dict] = []
        for rule in pattern_rules:
            col = rule.get("column", "")
            rule_type = rule.get("type", "")
            pattern = rule.get("pattern")
            if col not in df.columns:
                continue
            for _, row in df.iterrows():
                val = row[col]
                if pd.isna(val):
                    continue
                val_str = str(val).strip()
                if not val_str:
                    continue
                row_id = row.get(join_key, None)
                if rule_type == "date":
                    # Check for consistent date-like format (ISO date or datetime)
                    date_re = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?$")
                    if not date_re.match(val_str):
                        violations.append({
                            "row_id": row_id, "column": col,
                            "value": val_str, "expected_pattern": "YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS",
                        })
                elif rule_type == "numeric":
                    numeric_re = re.compile(r"^-?\d+(\.\d+)?$")
                    if not numeric_re.match(val_str):
                        violations.append({
                            "row_id": row_id, "column": col,
                            "value": val_str, "expected_pattern": "numeric (digits, optional decimal/minus)",
                        })
                elif rule_type == "pattern" and pattern:
                    if not re.match(pattern, val_str):
                        violations.append({
                            "row_id": row_id, "column": col,
                            "value": val_str, "expected_pattern": pattern,
                        })
        return violations
