"""Property-based tests for the ReconciliationEngine.

Feature: data-reconciliation
Property 14: Chunked processing equivalence
Validates: Requirements 9.1
"""

from __future__ import annotations

import os

from hypothesis import given, settings, strategies as st

from reconcile.config import NormalizationRule, ReconciliationConfig
from reconcile.engine import ReconciliationEngine

# Resolve sample data paths relative to the project root
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE_PATH = os.path.join(_PROJECT_ROOT, "data", "dbo_workers.csv")
TARGET_PATH = os.path.join(_PROJECT_ROOT, "data", "gold_workers.csv")

NORMALIZATION_RULES = [
    NormalizationRule(name="rename_columns"),
    NormalizationRule(name="lowercase_uuids", params={"uuid_columns": ["project_id"]}),
    NormalizationRule(name="coalesce_nulls"),
]


def _make_config(chunk_size: int) -> ReconciliationConfig:
    return ReconciliationConfig(
        source_path=SOURCE_PATH,
        target_path=TARGET_PATH,
        join_key="worker_id",
        normalization_rules=NORMALIZATION_RULES,
        soft_delete_column="DeletedAt",
        chunk_size=chunk_size,
    )


def _extract_worker_ids(report, category: str) -> set:
    """Extract worker_ids from discrepancies of a given category."""
    ids: set = set()
    for d in report.discrepancies:
        if d.category == category:
            wid = d.details.get("worker_id")
            if wid is not None:
                ids.add(wid)
    return ids


def _extract_field_mismatches(report) -> set[tuple]:
    """Extract (worker_id, field_name) pairs from field_mismatch discrepancies."""
    pairs: set[tuple] = set()
    for d in report.discrepancies:
        if d.category == "field_mismatch":
            wid = d.details.get("worker_id")
            field = d.details.get("field_name")
            if wid is not None and field is not None:
                pairs.add((wid, field))
    return pairs


@given(chunk_size=st.integers(min_value=1, max_value=10))
@settings(max_examples=100)
def test_chunked_equals_full(chunk_size: int) -> None:
    """**Validates: Requirements 9.1**

    For any pair of source and target DataFrames, running the reconciliation
    with chunked processing (any chunk_size > 0) SHALL produce the same set
    of discrepancies (same categories, same worker_ids, same field mismatches)
    as running with full in-memory processing.
    """
    # Run full in-memory
    full_config = _make_config(chunk_size=10_000)
    full_engine = ReconciliationEngine(full_config)
    full_report = full_engine.run()

    # Run chunked with the generated chunk_size
    chunked_config = _make_config(chunk_size=chunk_size)
    chunked_engine = ReconciliationEngine(chunked_config)
    chunked_report = chunked_engine.run_chunked()

    # Assert: same summary counts
    assert full_report.summary == chunked_report.summary, (
        f"Summary mismatch: full={full_report.summary}, chunked={chunked_report.summary}"
    )

    # Assert: same discrepancy categories
    full_categories = sorted(d.category for d in full_report.discrepancies)
    chunked_categories = sorted(d.category for d in chunked_report.discrepancies)
    assert full_categories == chunked_categories, (
        f"Category mismatch: full={full_categories}, chunked={chunked_categories}"
    )

    # Assert: same worker_ids in each category
    all_categories = set(full_categories)
    for cat in all_categories:
        full_ids = _extract_worker_ids(full_report, cat)
        chunked_ids = _extract_worker_ids(chunked_report, cat)
        assert full_ids == chunked_ids, (
            f"Worker ID mismatch for category '{cat}': "
            f"full={full_ids}, chunked={chunked_ids}"
        )

    # Assert: same field mismatches (worker_id, field_name pairs)
    full_mismatches = _extract_field_mismatches(full_report)
    chunked_mismatches = _extract_field_mismatches(chunked_report)
    assert full_mismatches == chunked_mismatches, (
        f"Field mismatch difference: full={full_mismatches}, chunked={chunked_mismatches}"
    )
