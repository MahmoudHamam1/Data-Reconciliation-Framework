"""Property-based tests for the Reporter module.

Feature: data-reconciliation
Property 9: Report summary counts match actual discrepancy counts
Validates: Requirements 6.2
"""

from __future__ import annotations

from collections import Counter

import pandas as pd
from hypothesis import given, settings, strategies as st

from reconcile.config import ReconciliationConfig
from reconcile.data_comparator import ComparisonResult, FieldMismatch, RowClassification
from reconcile.reporter import Reporter
from reconcile.schema_comparator import SchemaResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_config() -> ReconciliationConfig:
    return ReconciliationConfig(
        source_path="source.csv",
        target_path="target.csv",
        join_key="worker_id",
    )


def _empty_df() -> pd.DataFrame:
    return pd.DataFrame(columns=["worker_id"])


# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

@st.composite
def comparison_results(draw):
    """Generate a random ComparisonResult with varying discrepancy types.

    Produces random combinations of:
    - schema naming mismatches
    - missing columns
    - extra columns
    - missing rows
    - orphaned rows
    - soft-deleted exclusions
    - unexpected soft deletes
    - field mismatches (both null-handling and regular)
    """
    # Schema: random naming mismatches
    n_naming = draw(st.integers(min_value=0, max_value=5))
    naming_mismatches = [
        (f"Col{i}", f"col_{i}") for i in range(n_naming)
    ]

    # Schema: random missing columns
    n_missing_cols = draw(st.integers(min_value=0, max_value=5))
    missing_cols = [f"missing_col_{i}" for i in range(n_missing_cols)]

    # Schema: random extra columns
    n_extra_cols = draw(st.integers(min_value=0, max_value=5))
    extra_cols = [f"extra_col_{i}" for i in range(n_extra_cols)]

    schema_result = SchemaResult(
        matched_columns=[(s, t) for s, t in naming_mismatches],
        missing_from_target=missing_cols,
        extra_in_target=extra_cols,
        naming_mismatches=naming_mismatches,
    )

    # Row-level: generate unique worker_ids for each bucket
    next_id = 1

    n_missing_rows = draw(st.integers(min_value=0, max_value=5))
    missing_ids = list(range(next_id, next_id + n_missing_rows))
    next_id += n_missing_rows

    n_orphaned_rows = draw(st.integers(min_value=0, max_value=5))
    orphaned_ids = list(range(next_id, next_id + n_orphaned_rows))
    next_id += n_orphaned_rows

    n_soft_del = draw(st.integers(min_value=0, max_value=5))
    soft_del_ids = list(range(next_id, next_id + n_soft_del))
    next_id += n_soft_del

    n_unexpected = draw(st.integers(min_value=0, max_value=5))
    unexpected_ids = list(range(next_id, next_id + n_unexpected))
    next_id += n_unexpected

    row_classification = RowClassification(
        missing_rows=pd.DataFrame({"worker_id": missing_ids}) if missing_ids else _empty_df(),
        orphaned_rows=pd.DataFrame({"worker_id": orphaned_ids}) if orphaned_ids else _empty_df(),
        matched_rows=_empty_df(),
        soft_deleted_exclusions=pd.DataFrame({"worker_id": soft_del_ids}) if soft_del_ids else _empty_df(),
        unexpected_soft_deletes=pd.DataFrame({"worker_id": unexpected_ids}) if unexpected_ids else _empty_df(),
    )

    # Field mismatches: mix of null-handling and regular mismatches
    n_field_mismatches = draw(st.integers(min_value=0, max_value=8))
    field_mismatches = []
    for i in range(n_field_mismatches):
        is_null_type = draw(st.booleans())
        if is_null_type:
            # One side is None → will be categorized as null_handling
            field_mismatches.append(FieldMismatch(
                worker_id=next_id + i,
                field_name=f"field_{i}",
                source_value=None,
                target_value=f"val_{i}",
            ))
        else:
            # Both sides non-null → will be categorized as field_mismatch
            field_mismatches.append(FieldMismatch(
                worker_id=next_id + i,
                field_name=f"field_{i}",
                source_value=f"src_{i}",
                target_value=f"tgt_{i}",
            ))

    return ComparisonResult(
        schema_result=schema_result,
        row_classification=row_classification,
        field_mismatches=field_mismatches,
        fully_consistent_count=0,
    )


# ---------------------------------------------------------------------------
# Property 9: Report summary counts match actual discrepancy counts
# ---------------------------------------------------------------------------

@given(comparison=comparison_results())
@settings(max_examples=100)
def test_summary_counts_match_actual_discrepancy_counts(comparison):
    """**Validates: Requirements 6.2**

    For any DiscrepancyReport, the summary dict's count for each category
    SHALL equal the actual number of Discrepancy objects with that category
    in the discrepancies list, and every category present in discrepancies
    appears in summary.
    """
    reporter = Reporter()
    config = _make_config()
    report = reporter.build_report(comparison, config)

    # Count actual discrepancies by category
    actual_counts = Counter(d.category for d in report.discrepancies)

    # 1. For each category in summary, count matches actual discrepancy count
    for category, summary_count in report.summary.items():
        assert summary_count == actual_counts[category], (
            f"Summary count for '{category}' is {summary_count} "
            f"but found {actual_counts[category]} discrepancies"
        )

    # 2. Every category present in discrepancies appears in summary
    for category in actual_counts:
        assert category in report.summary, (
            f"Category '{category}' found in discrepancies but missing from summary"
        )

    # 3. Summary and actual counts have the same set of categories
    assert set(report.summary.keys()) == set(actual_counts.keys()), (
        f"Summary categories {set(report.summary.keys())} != "
        f"actual categories {set(actual_counts.keys())}"
    )


# ---------------------------------------------------------------------------
# Property 10: Report completeness — every discrepancy has a root cause
# ---------------------------------------------------------------------------

@given(comparison=comparison_results())
@settings(max_examples=100)
def test_every_discrepancy_has_root_cause(comparison):
    """**Validates: Requirements 6.1, 6.3**

    For any ComparisonResult that produces discrepancies, every Discrepancy
    in the resulting DiscrepancyReport SHALL have a non-empty root_cause string.
    """
    reporter = Reporter()
    config = _make_config()
    report = reporter.build_report(comparison, config)

    for d in report.discrepancies:
        assert isinstance(d.root_cause, str), (
            f"Discrepancy '{d.category}' root_cause is not a string: {d.root_cause!r}"
        )
        assert len(d.root_cause.strip()) > 0, (
            f"Discrepancy '{d.category}' has empty root_cause: {d.root_cause!r}"
        )


# ---------------------------------------------------------------------------
# Property 11: Report serialization round trip
# ---------------------------------------------------------------------------

@given(comparison=comparison_results())
@settings(max_examples=100)
def test_report_json_round_trip(comparison):
    """**Validates: Requirements 6.4**

    For any DiscrepancyReport, serializing to JSON and then deserializing back
    SHALL produce a report with identical summary counts and discrepancy count.
    """
    import json

    reporter = Reporter()
    config = _make_config()
    report = reporter.build_report(comparison, config)

    # Serialize to JSON
    json_str = reporter.to_json(report)

    # Deserialize back
    deserialized = json.loads(json_str)

    # Assert: summary counts are identical
    assert deserialized["summary"] == report.summary, (
        f"Summary mismatch after round trip: "
        f"original={report.summary}, deserialized={deserialized['summary']}"
    )

    # Assert: discrepancy count is identical
    assert len(deserialized["discrepancies"]) == len(report.discrepancies), (
        f"Discrepancy count mismatch after round trip: "
        f"original={len(report.discrepancies)}, deserialized={len(deserialized['discrepancies'])}"
    )


# ---------------------------------------------------------------------------
# Property 12: Fix recommendation completeness
# ---------------------------------------------------------------------------

@given(comparison=comparison_results())
@settings(max_examples=100)
def test_fix_recommendation_completeness(comparison):
    """**Validates: Requirements 7.1, 7.2, 7.3**

    Feature: data-reconciliation, Property 12: Fix recommendation completeness

    For any Discrepancy that has a fix_recommendation, the FixRecommendation
    SHALL have a non-empty authoritative_system, a non-empty action string,
    and a non-empty downstream_impacts list.
    """
    reporter = Reporter()
    config = _make_config()
    report = reporter.build_report(comparison, config)

    for d in report.discrepancies:
        if d.fix_recommendation is not None:
            rec = d.fix_recommendation

            # 7.1: authoritative_system must be non-empty
            assert isinstance(rec.authoritative_system, str), (
                f"Discrepancy '{d.category}' fix_recommendation.authoritative_system "
                f"is not a string: {rec.authoritative_system!r}"
            )
            assert len(rec.authoritative_system.strip()) > 0, (
                f"Discrepancy '{d.category}' has empty authoritative_system: "
                f"{rec.authoritative_system!r}"
            )

            # 7.2: action must be non-empty
            assert isinstance(rec.action, str), (
                f"Discrepancy '{d.category}' fix_recommendation.action "
                f"is not a string: {rec.action!r}"
            )
            assert len(rec.action.strip()) > 0, (
                f"Discrepancy '{d.category}' has empty action: {rec.action!r}"
            )

            # 7.3: downstream_impacts must be a non-empty list
            assert isinstance(rec.downstream_impacts, list), (
                f"Discrepancy '{d.category}' fix_recommendation.downstream_impacts "
                f"is not a list: {rec.downstream_impacts!r}"
            )
            assert len(rec.downstream_impacts) > 0, (
                f"Discrepancy '{d.category}' has empty downstream_impacts list"
            )
