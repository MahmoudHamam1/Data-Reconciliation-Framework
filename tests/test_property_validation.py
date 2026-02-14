"""Property tests for validation features: UUID format, intra-NULL consistency, patterns."""

import re
import string

import pandas as pd
import numpy as np
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from reconcile.config import NormalizationRule
from reconcile.normalizer import Normalizer
from reconcile.data_comparator import UUIDValidationFailure


def _make_normalizer():
    return Normalizer(rules=[])


# --- Property 15: UUID format validation ---

def _valid_uuid_strategy():
    """Generate valid UUID strings (8-4-4-4-12 hex)."""
    hex_chars = "0123456789abcdefABCDEF"
    return st.tuples(
        st.text(alphabet=hex_chars, min_size=8, max_size=8),
        st.text(alphabet=hex_chars, min_size=4, max_size=4),
        st.text(alphabet=hex_chars, min_size=4, max_size=4),
        st.text(alphabet=hex_chars, min_size=4, max_size=4),
        st.text(alphabet=hex_chars, min_size=12, max_size=12),
    ).map(lambda t: f"{t[0]}-{t[1]}-{t[2]}-{t[3]}-{t[4]}")


def _invalid_uuid_with_non_hex():
    """Generate UUID-shaped strings with non-hex characters."""
    non_hex = "ghijklmnopqrstuvwxyz"
    return st.tuples(
        st.text(alphabet=non_hex, min_size=1, max_size=4),
        st.text(alphabet="0123456789abcdef", min_size=4, max_size=8),
    ).map(lambda t: f"{t[1][:8]}-{t[1][:4]}-{t[1][:4]}-{t[1][:4]}-{t[0]}{'a' * (12 - len(t[0]))}")


@given(uuid_val=_valid_uuid_strategy())
@settings(max_examples=100)
def test_valid_uuid_produces_no_failures(uuid_val):
    """Property 15: Valid UUIDs produce no validation failures.

    **Validates: Requirements 12.1, 12.2, 12.3**
    """
    norm = _make_normalizer()
    df = pd.DataFrame({"id": [1], "project_id": [uuid_val]})
    failures = norm.validate_uuids(df, ["project_id"], "id")
    assert len(failures) == 0


@given(bad_char=st.sampled_from(list("ghijklmnopqrstuvwxyz")))
@settings(max_examples=100)
def test_non_hex_uuid_produces_failure(bad_char):
    """Property 15: UUIDs with non-hex characters produce validation failures.

    **Validates: Requirements 12.1, 12.2, 12.3**
    """
    norm = _make_normalizer()
    invalid_uuid = f"12345678-1234-1234-1234-{bad_char * 12}"
    df = pd.DataFrame({"id": [1], "project_id": [invalid_uuid]})
    failures = norm.validate_uuids(df, ["project_id"], "id")
    assert len(failures) == 1
    assert failures[0].reason == "non_hex_characters"
    assert failures[0].row_id == 1
    assert failures[0].column == "project_id"



# --- Property 16: Intra-dataset NULL consistency detection ---

@given(
    n_null_string=st.integers(min_value=1, max_value=5),
    n_empty_string=st.integers(min_value=1, max_value=5),
    n_normal=st.integers(min_value=0, max_value=5),
)
@settings(max_examples=100)
def test_mixed_null_representations_flagged(n_null_string, n_empty_string, n_normal):
    """Property 16: When a column has both 'NULL' and '' representations, flag it.

    **Validates: Requirements 13.1, 13.2, 13.4**
    """
    norm = _make_normalizer()
    ids = list(range(1, n_null_string + n_empty_string + n_normal + 1))
    values = (
        ["NULL"] * n_null_string
        + [""] * n_empty_string
        + ["valid"] * n_normal
    )
    df = pd.DataFrame({"id": ids, "field": values})
    result = norm.detect_intra_null_inconsistency(df, "id")
    assert len(result) == 1
    assert result[0]["field"] == "field"
    assert "NULL_string" in result[0]["representations"]
    assert "empty_string" in result[0]["representations"]


@given(n_rows=st.integers(min_value=1, max_value=10))
@settings(max_examples=100)
def test_consistent_null_not_flagged(n_rows):
    """Property 16: When a column uses only one null representation, no flag.

    **Validates: Requirements 13.1, 13.2, 13.4**
    """
    norm = _make_normalizer()
    df = pd.DataFrame({"id": list(range(n_rows)), "field": ["NULL"] * n_rows})
    result = norm.detect_intra_null_inconsistency(df, "id")
    assert len(result) == 0


# --- Property 17: Soft delete recommendations contain actionable options ---
# (This will be tested after Task 16 updates the reporter)


# --- Property 18: Data type and pattern validation ---

@given(
    valid_date=st.dates().map(lambda d: d.isoformat()),
)
@settings(max_examples=100)
def test_valid_dates_produce_no_violations(valid_date):
    """Property 18: Valid ISO dates produce no pattern violations.

    **Validates: Requirements 15.2, 15.3, 15.4, 15.5**
    """
    norm = _make_normalizer()
    df = pd.DataFrame({"id": [1], "hire_date": [valid_date]})
    rules = [{"column": "hire_date", "type": "date"}]
    violations = norm.validate_patterns(df, rules, "id")
    assert len(violations) == 0


@given(
    num=st.one_of(
        st.integers().map(str),
        st.floats(allow_nan=False, allow_infinity=False).map(lambda f: f"{f:.2f}"),
    ),
)
@settings(max_examples=100)
def test_valid_numerics_produce_no_violations(num):
    """Property 18: Valid numeric strings produce no violations.

    **Validates: Requirements 15.2, 15.3, 15.4, 15.5**
    """
    norm = _make_normalizer()
    df = pd.DataFrame({"id": [1], "val": [num]})
    rules = [{"column": "val", "type": "numeric"}]
    violations = norm.validate_patterns(df, rules, "id")
    assert len(violations) == 0

# --- Property 17: Soft delete recommendations contain actionable options ---

from reconcile.config import ReconciliationConfig, NormalizationRule
from reconcile.data_comparator import (
    ComparisonResult, RowClassification, FieldMismatch, PreNormalizationInfo, ValidationResult,
)
from reconcile.schema_comparator import SchemaResult
from reconcile.reporter import Reporter


@given(worker_id=st.integers(min_value=1, max_value=9999))
@settings(max_examples=100)
def test_soft_delete_exclusion_has_actionable_options(worker_id):
    """Property 17: Soft-deleted exclusion recommendations contain flag/exclude/archive.

    **Validates: Requirements 14.3, 14.4**
    """
    config = ReconciliationConfig(
        source_path="src.csv", target_path="tgt.csv", join_key="worker_id",
        soft_delete_column="deleted_at",
    )
    # Build a ComparisonResult with one soft-deleted exclusion
    soft_del_df = pd.DataFrame({
        "worker_id": [worker_id],
        "deleted_at_source": ["2024-01-01"],
    })
    row_cls = RowClassification(
        missing_rows=pd.DataFrame(columns=["worker_id"]),
        orphaned_rows=pd.DataFrame(columns=["worker_id"]),
        matched_rows=pd.DataFrame(columns=["worker_id"]),
        soft_deleted_exclusions=soft_del_df,
        unexpected_soft_deletes=pd.DataFrame(columns=["worker_id"]),
    )
    comparison = ComparisonResult(
        schema_result=SchemaResult(matched_columns=[], missing_from_target=[], extra_in_target=[], naming_mismatches=[]),
        row_classification=row_cls,
        field_mismatches=[],
        fully_consistent_count=0,
    )
    reporter = Reporter()
    report = reporter.build_report(comparison, config)
    soft_del_discs = [d for d in report.discrepancies if d.category == "soft_deleted_exclusion"]
    assert len(soft_del_discs) == 1
    action = soft_del_discs[0].fix_recommendation.action.lower()
    assert "flag" in action
    assert "exclude" in action
    assert "archive" in action
    assert "no action needed" not in action
