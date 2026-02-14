"""Unit tests for the Normalizer component."""

import numpy as np
import pandas as pd
import pytest

from reconcile.config import NormalizationRule
from reconcile.normalizer import Normalizer, _pascal_to_snake


# --- _pascal_to_snake helper ---

class TestPascalToSnake:
    def test_simple_two_words(self):
        assert _pascal_to_snake("WorkerName") == "worker_name"

    def test_trailing_acronym(self):
        assert _pascal_to_snake("WorkerID") == "worker_id"

    def test_leading_acronym(self):
        assert _pascal_to_snake("HTTPResponse") == "http_response"

    def test_single_word(self):
        assert _pascal_to_snake("Status") == "status"

    def test_already_snake_case(self):
        assert _pascal_to_snake("worker_name") == "worker_name"

    def test_all_caps(self):
        assert _pascal_to_snake("ID") == "id"

    def test_multiple_words(self):
        assert _pascal_to_snake("CreatedAt") == "created_at"

    def test_mixed_acronym_and_word(self):
        assert _pascal_to_snake("ProjectID") == "project_id"


# --- rename_columns_to_snake_case ---

class TestRenameColumns:
    def test_renames_pascal_columns(self):
        df = pd.DataFrame({"WorkerID": [1], "WorkerName": ["Alice"], "HireDate": ["2024-01-01"]})
        norm = Normalizer(rules=[])
        result = norm.rename_columns_to_snake_case(df)
        assert list(result.columns) == ["worker_id", "worker_name", "hire_date"]

    def test_preserves_data(self):
        df = pd.DataFrame({"WorkerID": [1, 2], "Status": ["Active", "Inactive"]})
        norm = Normalizer(rules=[])
        result = norm.rename_columns_to_snake_case(df)
        assert list(result["worker_id"]) == [1, 2]
        assert list(result["status"]) == ["Active", "Inactive"]

    def test_column_count_unchanged(self):
        df = pd.DataFrame({"A": [1], "BB": [2], "CCC": [3]})
        norm = Normalizer(rules=[])
        result = norm.rename_columns_to_snake_case(df)
        assert len(result.columns) == 3


# --- lowercase_uuids ---

class TestLowercaseUuids:
    def test_lowercases_uuid_column(self):
        df = pd.DataFrame({"project_id": ["A1B2C3D4-E5F6-7890-ABCD-EF1234567890"]})
        norm = Normalizer(rules=[])
        result = norm.lowercase_uuids(df, ["project_id"])
        assert result["project_id"].iloc[0] == "a1b2c3d4-e5f6-7890-abcd-ef1234567890"

    def test_ignores_columns_not_in_list(self):
        df = pd.DataFrame({"project_id": ["ABC"], "name": ["XYZ"]})
        norm = Normalizer(rules=[])
        result = norm.lowercase_uuids(df, ["project_id"])
        assert result["name"].iloc[0] == "XYZ"

    def test_missing_column_is_safe(self):
        df = pd.DataFrame({"name": ["Alice"]})
        norm = Normalizer(rules=[])
        result = norm.lowercase_uuids(df, ["nonexistent"])
        assert list(result.columns) == ["name"]


# --- coalesce_nulls ---

class TestCoalesceNulls:
    def test_null_string_becomes_nan(self):
        df = pd.DataFrame({"crew_id": ["NULL"]})
        norm = Normalizer(rules=[])
        result = norm.coalesce_nulls(df)
        assert pd.isna(result["crew_id"].iloc[0])

    def test_empty_string_becomes_nan(self):
        df = pd.DataFrame({"crew_id": [""]})
        norm = Normalizer(rules=[])
        result = norm.coalesce_nulls(df)
        assert pd.isna(result["crew_id"].iloc[0])

    def test_whitespace_only_becomes_nan(self):
        df = pd.DataFrame({"crew_id": ["   "]})
        norm = Normalizer(rules=[])
        result = norm.coalesce_nulls(df)
        assert pd.isna(result["crew_id"].iloc[0])

    def test_preserves_normal_values(self):
        df = pd.DataFrame({"name": ["Alice", "Bob"]})
        norm = Normalizer(rules=[])
        result = norm.coalesce_nulls(df)
        assert list(result["name"]) == ["Alice", "Bob"]

    def test_preserves_non_string_columns(self):
        df = pd.DataFrame({"worker_id": [1, 2, 3]})
        norm = Normalizer(rules=[])
        result = norm.coalesce_nulls(df)
        assert list(result["worker_id"]) == [1, 2, 3]


# --- normalize orchestrator ---

class TestNormalize:
    def test_applies_enabled_rules_in_order(self):
        rules = [
            NormalizationRule(name="rename_columns", enabled=True),
            NormalizationRule(name="lowercase_uuids", enabled=True, params={"uuid_columns": ["project_id"]}),
            NormalizationRule(name="coalesce_nulls", enabled=True),
        ]
        df = pd.DataFrame({
            "ProjectID": ["A1B2C3D4-E5F6-7890-ABCD-EF1234567890"],
            "CrewID": ["NULL"],
            "WorkerName": ["Alice"],
        })
        norm = Normalizer(rules=rules)
        result = norm.normalize(df)

        assert "project_id" in result.columns
        assert result["project_id"].iloc[0] == "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
        assert pd.isna(result["crew_id"].iloc[0])
        assert result["worker_name"].iloc[0] == "Alice"

    def test_skips_disabled_rules(self):
        rules = [
            NormalizationRule(name="rename_columns", enabled=False),
            NormalizationRule(name="coalesce_nulls", enabled=True),
        ]
        df = pd.DataFrame({"WorkerName": ["Alice"], "CrewID": ["NULL"]})
        norm = Normalizer(rules=rules)
        result = norm.normalize(df)

        # rename was disabled, so PascalCase columns remain
        assert "WorkerName" in result.columns
        # coalesce was enabled
        assert pd.isna(result["CrewID"].iloc[0])

    def test_empty_rules_returns_copy(self):
        df = pd.DataFrame({"A": [1, 2]})
        norm = Normalizer(rules=[])
        result = norm.normalize(df)
        assert list(result["A"]) == [1, 2]
        # Verify it's a copy, not the same object
        assert result is not df
