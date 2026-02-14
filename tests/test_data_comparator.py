"""Unit tests for the DataComparator component."""

import math

import pandas as pd
import pytest

from reconcile.data_comparator import (
    ComparisonResult,
    DataComparator,
    FieldMismatch,
    RowClassification,
    _values_equal,
)
from reconcile.schema_comparator import SchemaResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _source_df(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def _target_df(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def _simple_schema_result(matched_cols: list[str], join_key: str = "worker_id") -> SchemaResult:
    """Build a SchemaResult where source and target column names are identical."""
    return SchemaResult(
        matched_columns=[(c, c) for c in [join_key] + matched_cols],
        missing_from_target=[],
        extra_in_target=[],
        naming_mismatches=[],
    )


# ---------------------------------------------------------------------------
# Tests: _values_equal helper
# ---------------------------------------------------------------------------

class TestValuesEqual:
    def test_both_nan(self):
        assert _values_equal(float("nan"), float("nan")) is True

    def test_both_none(self):
        assert _values_equal(None, None) is True

    def test_nan_and_none(self):
        assert _values_equal(float("nan"), None) is True

    def test_one_nan(self):
        assert _values_equal(float("nan"), 1) is False
        assert _values_equal("a", float("nan")) is False

    def test_equal_values(self):
        assert _values_equal(42, 42) is True
        assert _values_equal("hello", "hello") is True

    def test_unequal_values(self):
        assert _values_equal(1, 2) is False
        assert _values_equal("a", "b") is False


# ---------------------------------------------------------------------------
# Tests: classify_rows — basic partitioning
# ---------------------------------------------------------------------------

class TestClassifyRowsBasic:
    def test_all_matched(self):
        source = _source_df([{"worker_id": 1, "name": "Alice"}, {"worker_id": 2, "name": "Bob"}])
        target = _target_df([{"worker_id": 1, "name": "Alice"}, {"worker_id": 2, "name": "Bob"}])
        comp = DataComparator(join_key="worker_id")

        result = comp.classify_rows(source, target)

        assert set(result.matched_rows["worker_id"]) == {1, 2}
        assert len(result.missing_rows) == 0
        assert len(result.orphaned_rows) == 0

    def test_missing_rows(self):
        source = _source_df([{"worker_id": 1}, {"worker_id": 2}, {"worker_id": 3}])
        target = _target_df([{"worker_id": 1}])
        comp = DataComparator(join_key="worker_id")

        result = comp.classify_rows(source, target)

        assert set(result.missing_rows["worker_id"]) == {2, 3}
        assert set(result.matched_rows["worker_id"]) == {1}
        assert len(result.orphaned_rows) == 0

    def test_orphaned_rows(self):
        source = _source_df([{"worker_id": 1}])
        target = _target_df([{"worker_id": 1}, {"worker_id": 99}])
        comp = DataComparator(join_key="worker_id")

        result = comp.classify_rows(source, target)

        assert set(result.orphaned_rows["worker_id"]) == {99}
        assert set(result.matched_rows["worker_id"]) == {1}

    def test_empty_source(self):
        source = _source_df([])
        source["worker_id"] = pd.Series(dtype="int64")
        target = _target_df([{"worker_id": 1}])
        comp = DataComparator(join_key="worker_id")

        result = comp.classify_rows(source, target)

        assert len(result.matched_rows) == 0
        assert len(result.missing_rows) == 0
        assert set(result.orphaned_rows["worker_id"]) == {1}

    def test_empty_target(self):
        source = _source_df([{"worker_id": 1}])
        target = _target_df([])
        target["worker_id"] = pd.Series(dtype="int64")
        comp = DataComparator(join_key="worker_id")

        result = comp.classify_rows(source, target)

        assert len(result.matched_rows) == 0
        assert set(result.missing_rows["worker_id"]) == {1}
        assert len(result.orphaned_rows) == 0

    def test_both_empty(self):
        source = pd.DataFrame({"worker_id": pd.Series(dtype="int64")})
        target = pd.DataFrame({"worker_id": pd.Series(dtype="int64")})
        comp = DataComparator(join_key="worker_id")

        result = comp.classify_rows(source, target)

        assert len(result.matched_rows) == 0
        assert len(result.missing_rows) == 0
        assert len(result.orphaned_rows) == 0


# ---------------------------------------------------------------------------
# Tests: classify_rows — soft delete handling
# ---------------------------------------------------------------------------

class TestClassifyRowsSoftDelete:
    def test_soft_deleted_absent_is_exclusion(self):
        """Req 5.1: soft-deleted source row absent from target → exclusion, not missing."""
        source = _source_df([
            {"worker_id": 1, "deleted_at": None},
            {"worker_id": 2, "deleted_at": "2024-01-15"},
        ])
        target = _target_df([{"worker_id": 1}])
        comp = DataComparator(join_key="worker_id", soft_delete_column="deleted_at")

        result = comp.classify_rows(source, target)

        assert len(result.missing_rows) == 0  # worker 2 is NOT missing
        assert set(result.soft_deleted_exclusions["worker_id"]) == {2}
        assert set(result.matched_rows["worker_id"]) == {1}

    def test_soft_deleted_present_is_unexpected(self):
        """Req 5.2: soft-deleted source row present in target → unexpected."""
        source = _source_df([
            {"worker_id": 1, "deleted_at": "2024-01-15"},
        ])
        target = _target_df([{"worker_id": 1}])
        comp = DataComparator(join_key="worker_id", soft_delete_column="deleted_at")

        result = comp.classify_rows(source, target)

        assert set(result.unexpected_soft_deletes["worker_id"]) == {1}
        assert len(result.matched_rows) == 0  # reclassified out of matched

    def test_null_deleted_at_absent_is_genuine_missing(self):
        """Req 5.3: null DeletedAt + absent from target → genuine missing."""
        source = _source_df([
            {"worker_id": 1, "deleted_at": None},
        ])
        target = _target_df([])
        target["worker_id"] = pd.Series(dtype="int64")
        comp = DataComparator(join_key="worker_id", soft_delete_column="deleted_at")

        result = comp.classify_rows(source, target)

        assert set(result.missing_rows["worker_id"]) == {1}
        assert len(result.soft_deleted_exclusions) == 0

    def test_no_soft_delete_column_configured(self):
        """When soft_delete_column is None, all absent rows are missing."""
        source = _source_df([
            {"worker_id": 1, "deleted_at": "2024-01-15"},
            {"worker_id": 2, "deleted_at": None},
        ])
        target = _target_df([])
        target["worker_id"] = pd.Series(dtype="int64")
        comp = DataComparator(join_key="worker_id")

        result = comp.classify_rows(source, target)

        assert set(result.missing_rows["worker_id"]) == {1, 2}
        assert len(result.soft_deleted_exclusions) == 0

    def test_mixed_soft_delete_scenario(self):
        """Combined scenario with all classification buckets populated."""
        source = _source_df([
            {"worker_id": 1, "deleted_at": None},       # matched
            {"worker_id": 2, "deleted_at": "2024-01-15"},  # soft-deleted, absent → exclusion
            {"worker_id": 3, "deleted_at": None},       # missing (genuine)
            {"worker_id": 4, "deleted_at": "2024-02-01"},  # soft-deleted, present → unexpected
        ])
        target = _target_df([
            {"worker_id": 1},
            {"worker_id": 4},
            {"worker_id": 99},  # orphaned
        ])
        comp = DataComparator(join_key="worker_id", soft_delete_column="deleted_at")

        result = comp.classify_rows(source, target)

        assert set(result.matched_rows["worker_id"]) == {1}
        assert set(result.missing_rows["worker_id"]) == {3}
        assert set(result.orphaned_rows["worker_id"]) == {99}
        assert set(result.soft_deleted_exclusions["worker_id"]) == {2}
        assert set(result.unexpected_soft_deletes["worker_id"]) == {4}


# ---------------------------------------------------------------------------
# Tests: compare_fields
# ---------------------------------------------------------------------------

class TestCompareFields:
    def test_all_fields_match(self):
        matched = pd.DataFrame({
            "worker_id": [1],
            "name_source": ["Alice"],
            "name_target": ["Alice"],
            "status_source": ["Active"],
            "status_target": ["Active"],
        })
        comp = DataComparator(join_key="worker_id")

        mismatches, consistent = comp.compare_fields(matched, ["name", "status"])

        assert mismatches == []
        assert consistent == 1

    def test_field_mismatch_detected(self):
        matched = pd.DataFrame({
            "worker_id": [1],
            "name_source": ["Alice"],
            "name_target": ["Alicia"],
        })
        comp = DataComparator(join_key="worker_id")

        mismatches, consistent = comp.compare_fields(matched, ["name"])

        assert len(mismatches) == 1
        assert mismatches[0].worker_id == 1
        assert mismatches[0].field_name == "name"
        assert mismatches[0].source_value == "Alice"
        assert mismatches[0].target_value == "Alicia"
        assert consistent == 0

    def test_nan_values_considered_equal(self):
        matched = pd.DataFrame({
            "worker_id": [1],
            "trade_id_source": [float("nan")],
            "trade_id_target": [float("nan")],
        })
        comp = DataComparator(join_key="worker_id")

        mismatches, consistent = comp.compare_fields(matched, ["trade_id"])

        assert mismatches == []
        assert consistent == 1

    def test_nan_vs_value_is_mismatch(self):
        matched = pd.DataFrame({
            "worker_id": [1],
            "crew_id_source": [float("nan")],
            "crew_id_target": [5.0],
        })
        comp = DataComparator(join_key="worker_id")

        mismatches, consistent = comp.compare_fields(matched, ["crew_id"])

        assert len(mismatches) == 1
        assert mismatches[0].field_name == "crew_id"

    def test_multiple_rows_mixed(self):
        matched = pd.DataFrame({
            "worker_id": [1, 2, 3],
            "name_source": ["Alice", "Bob", "Carol"],
            "name_target": ["Alice", "Robert", "Carol"],
        })
        comp = DataComparator(join_key="worker_id")

        mismatches, consistent = comp.compare_fields(matched, ["name"])

        assert len(mismatches) == 1
        assert mismatches[0].worker_id == 2
        assert consistent == 2

    def test_empty_matched_df(self):
        matched = pd.DataFrame({
            "worker_id": pd.Series(dtype="int64"),
            "name_source": pd.Series(dtype="str"),
            "name_target": pd.Series(dtype="str"),
        })
        comp = DataComparator(join_key="worker_id")

        mismatches, consistent = comp.compare_fields(matched, ["name"])

        assert mismatches == []
        assert consistent == 0


# ---------------------------------------------------------------------------
# Tests: run() orchestrator
# ---------------------------------------------------------------------------

class TestRun:
    def test_run_combines_schema_and_data(self):
        source = _source_df([
            {"worker_id": 1, "name": "Alice", "status": "Active"},
            {"worker_id": 2, "name": "Bob", "status": "Active"},
        ])
        target = _target_df([
            {"worker_id": 1, "name": "Alice", "status": "Active"},
            {"worker_id": 2, "name": "Robert", "status": "Active"},
        ])
        schema = _simple_schema_result(["name", "status"])
        comp = DataComparator(join_key="worker_id")

        result = comp.run(source, target, schema)

        assert isinstance(result, ComparisonResult)
        assert result.schema_result is schema
        assert len(result.row_classification.matched_rows) == 2
        assert len(result.field_mismatches) == 1
        assert result.field_mismatches[0].field_name == "name"
        assert result.fully_consistent_count == 1

    def test_run_with_missing_and_orphaned(self):
        source = _source_df([
            {"worker_id": 1, "name": "Alice"},
            {"worker_id": 3, "name": "Carol"},
        ])
        target = _target_df([
            {"worker_id": 1, "name": "Alice"},
            {"worker_id": 99, "name": "Unknown"},
        ])
        schema = _simple_schema_result(["name"])
        comp = DataComparator(join_key="worker_id")

        result = comp.run(source, target, schema)

        assert set(result.row_classification.missing_rows["worker_id"]) == {3}
        assert set(result.row_classification.orphaned_rows["worker_id"]) == {99}
        assert result.fully_consistent_count == 1  # worker 1 matches

    def test_run_with_soft_deletes(self):
        source = _source_df([
            {"worker_id": 1, "name": "Alice", "deleted_at": None},
            {"worker_id": 2, "name": "Bob", "deleted_at": "2024-01-15"},
        ])
        target = _target_df([
            {"worker_id": 1, "name": "Alice"},
        ])
        schema = _simple_schema_result(["name"])
        comp = DataComparator(join_key="worker_id", soft_delete_column="deleted_at")

        result = comp.run(source, target, schema)

        assert len(result.row_classification.missing_rows) == 0
        assert set(result.row_classification.soft_deleted_exclusions["worker_id"]) == {2}
        assert result.fully_consistent_count == 1

    def test_run_excludes_join_key_from_field_comparison(self):
        """The join key itself should not be compared as a field."""
        source = _source_df([{"worker_id": 1, "name": "Alice"}])
        target = _target_df([{"worker_id": 1, "name": "Alice"}])
        schema = _simple_schema_result(["name"])
        comp = DataComparator(join_key="worker_id")

        result = comp.run(source, target, schema)

        # No mismatches — join key is excluded from field comparison
        assert result.field_mismatches == []
        assert result.fully_consistent_count == 1
