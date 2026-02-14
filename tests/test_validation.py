"""Unit tests for validation features: UUID format, intra-NULL consistency, patterns."""

import pandas as pd
import numpy as np
import pytest

from reconcile.config import NormalizationRule
from reconcile.normalizer import Normalizer


def _make_normalizer():
    return Normalizer(rules=[])


class TestUUIDValidation:
    """Unit tests for UUID format validation."""

    def test_valid_uuid_no_failures(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "pid": ["57eee601-8c8f-4b2a-9a1e-abc123456789"]})
        assert norm.validate_uuids(df, ["pid"], "id") == []

    def test_non_hex_characters_detected(self):
        """The known invalid UUID from gold_workers.csv."""
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1006], "pid": ["c9d8e7f6-abcd-1234-5678-mnop12345678"]})
        failures = norm.validate_uuids(df, ["pid"], "id")
        assert len(failures) == 1
        assert failures[0].reason == "non_hex_characters"
        assert failures[0].row_id == 1006
        assert failures[0].value == "c9d8e7f6-abcd-1234-5678-mnop12345678"

    def test_truncated_uuid(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "pid": ["57eee601-8c8f-4b2a"]})
        failures = norm.validate_uuids(df, ["pid"], "id")
        assert len(failures) == 1
        assert failures[0].reason == "invalid_length"

    def test_extra_characters_uuid(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "pid": ["57eee601-8c8f-4b2a-9a1e-abc123456789-extra"]})
        failures = norm.validate_uuids(df, ["pid"], "id")
        assert len(failures) == 1
        assert failures[0].reason == "invalid_length"

    def test_missing_hyphens(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "pid": ["57eee6018c8f4b2a9a1eabc123456789"]})
        failures = norm.validate_uuids(df, ["pid"], "id")
        assert len(failures) == 1
        assert failures[0].reason == "invalid_length"

    def test_null_values_skipped(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1, 2], "pid": [np.nan, "57eee601-8c8f-4b2a-9a1e-abc123456789"]})
        assert norm.validate_uuids(df, ["pid"], "id") == []

    def test_multiple_rows_mixed(self):
        norm = _make_normalizer()
        df = pd.DataFrame({
            "id": [1, 2, 3],
            "pid": [
                "57eee601-8c8f-4b2a-9a1e-abc123456789",  # valid
                "c9d8e7f6-abcd-1234-5678-mnop12345678",  # non-hex
                "short-uuid",  # too short
            ],
        })
        failures = norm.validate_uuids(df, ["pid"], "id")
        assert len(failures) == 2


class TestIntraNullConsistency:
    """Unit tests for intra-dataset NULL consistency detection."""

    def test_mixed_null_representations_detected(self):
        """crew_id has both 'NULL' string and empty string in source."""
        norm = _make_normalizer()
        df = pd.DataFrame({
            "worker_id": [1003, 1005],
            "crew_id": ["NULL", ""],
        })
        result = norm.detect_intra_null_inconsistency(df, "worker_id")
        assert len(result) == 1
        assert result[0]["field"] == "crew_id"
        assert "NULL_string" in result[0]["representations"]
        assert "empty_string" in result[0]["representations"]

    def test_consistent_null_no_flag(self):
        norm = _make_normalizer()
        df = pd.DataFrame({
            "worker_id": [1, 2, 3],
            "crew_id": ["", "", "12"],
        })
        result = norm.detect_intra_null_inconsistency(df, "worker_id")
        assert len(result) == 0

    def test_all_null_string_no_flag(self):
        norm = _make_normalizer()
        df = pd.DataFrame({
            "worker_id": [1, 2],
            "crew_id": ["NULL", "NULL"],
        })
        result = norm.detect_intra_null_inconsistency(df, "worker_id")
        assert len(result) == 0

    def test_join_key_excluded(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"worker_id": ["NULL", ""], "name": ["a", "b"]})
        result = norm.detect_intra_null_inconsistency(df, "worker_id")
        assert all(r["field"] != "worker_id" for r in result)


class TestPatternValidation:
    """Unit tests for data type and pattern validation."""

    def test_date_format_valid(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "hire_date": ["2023-06-15"]})
        rules = [{"column": "hire_date", "type": "date"}]
        assert norm.validate_patterns(df, rules, "id") == []

    def test_date_format_invalid(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "hire_date": ["06/15/2023"]})
        rules = [{"column": "hire_date", "type": "date"}]
        violations = norm.validate_patterns(df, rules, "id")
        assert len(violations) == 1

    def test_numeric_valid(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "trade_id": ["5"]})
        rules = [{"column": "trade_id", "type": "numeric"}]
        assert norm.validate_patterns(df, rules, "id") == []

    def test_numeric_invalid(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "trade_id": ["five"]})
        rules = [{"column": "trade_id", "type": "numeric"}]
        violations = norm.validate_patterns(df, rules, "id")
        assert len(violations) == 1

    def test_regex_pattern_valid(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "worker_code": ["W-001"]})
        rules = [{"column": "worker_code", "type": "pattern", "pattern": r"^W-\d{3}$"}]
        assert norm.validate_patterns(df, rules, "id") == []

    def test_regex_pattern_invalid(self):
        norm = _make_normalizer()
        df = pd.DataFrame({"id": [1], "worker_code": ["WORKER001"]})
        rules = [{"column": "worker_code", "type": "pattern", "pattern": r"^W-\d{3}$"}]
        violations = norm.validate_patterns(df, rules, "id")
        assert len(violations) == 1
        assert violations[0]["expected_pattern"] == r"^W-\d{3}$"
