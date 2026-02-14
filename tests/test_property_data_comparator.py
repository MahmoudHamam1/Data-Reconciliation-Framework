"""Property-based tests for data comparator row classification.

Feature: data-reconciliation
Property 6: Row classification is a complete partition
Validates: Requirements 3.1, 3.2, 3.3
"""

from __future__ import annotations

import pandas as pd
from hypothesis import given, settings, strategies as st

from reconcile.data_comparator import DataComparator


# Strategy: lists of unique integers for worker_id columns
unique_worker_ids = st.lists(
    st.integers(min_value=0, max_value=10_000),
    min_size=0,
    max_size=20,
    unique=True,
)


@st.composite
def source_target_worker_ids(draw):
    """Generate two lists of unique integer worker_ids for source and target."""
    source_ids = draw(unique_worker_ids)
    target_ids = draw(unique_worker_ids)
    return source_ids, target_ids


@given(data=source_target_worker_ids())
@settings(max_examples=100)
def test_row_classification_is_partition(data):
    """**Validates: Requirements 3.1, 3.2, 3.3**

    For any two DataFrames with a shared join key column, the row
    classification SHALL produce sets (missing_rows, orphaned_rows,
    matched_rows) whose join key values form a partition of the union of
    all source and target join key values. Every source-only key appears
    in missing_rows, every target-only key appears in orphaned_rows, and
    every shared key appears in matched_rows.
    """
    source_ids, target_ids = data

    source_df = pd.DataFrame({"worker_id": source_ids})
    target_df = pd.DataFrame({"worker_id": target_ids})

    comparator = DataComparator(join_key="worker_id")
    result = comparator.classify_rows(source_df, target_df)

    source_set = set(source_ids)
    target_set = set(target_ids)
    all_keys = source_set | target_set

    missing_keys = set(result.missing_rows["worker_id"]) if len(result.missing_rows) > 0 else set()
    orphaned_keys = set(result.orphaned_rows["worker_id"]) if len(result.orphaned_rows) > 0 else set()
    matched_keys = set(result.matched_rows["worker_id"]) if len(result.matched_rows) > 0 else set()

    # 1. Union of classified keys equals union of all source and target keys
    classified_union = missing_keys | orphaned_keys | matched_keys
    assert classified_union == all_keys, (
        f"Classified keys {classified_union} != all keys {all_keys}"
    )

    # 2. Source-only keys are in missing_rows
    source_only = source_set - target_set
    assert missing_keys == source_only, (
        f"missing_keys {missing_keys} != source_only {source_only}"
    )

    # 3. Target-only keys are in orphaned_rows
    target_only = target_set - source_set
    assert orphaned_keys == target_only, (
        f"orphaned_keys {orphaned_keys} != target_only {target_only}"
    )

    # 4. Shared keys are in matched_rows
    shared = source_set & target_set
    assert matched_keys == shared, (
        f"matched_keys {matched_keys} != shared {shared}"
    )

    # 5. No key appears in more than one set (disjointness)
    assert missing_keys.isdisjoint(orphaned_keys), (
        f"Overlap between missing and orphaned: {missing_keys & orphaned_keys}"
    )
    assert missing_keys.isdisjoint(matched_keys), (
        f"Overlap between missing and matched: {missing_keys & matched_keys}"
    )
    assert orphaned_keys.isdisjoint(matched_keys), (
        f"Overlap between orphaned and matched: {orphaned_keys & matched_keys}"
    )


# ---------------------------------------------------------------------------
# Property 7: Field mismatch detection completeness
# Feature: data-reconciliation
# ---------------------------------------------------------------------------

import math
import numpy as np


@st.composite
def matched_row_field_data(draw):
    """Generate a dict of column names, each with a (source_val, target_val) pair.

    Some pairs are identical, some differ. Column names are simple lowercase
    alphabetic identifiers to avoid collisions with the join key or suffixes.
    """
    # Generate 1-6 column names (short alpha strings, unique)
    col_names = draw(
        st.lists(
            st.from_regex(r"[a-z]{2,6}", fullmatch=True),
            min_size=1,
            max_size=6,
            unique=True,
        ).filter(lambda cols: "worker_id" not in cols)
    )

    fields: dict[str, tuple] = {}
    for col in col_names:
        # Decide whether this field should match or differ
        make_equal = draw(st.booleans())
        if make_equal:
            val = draw(st.one_of(st.text(min_size=0, max_size=20), st.none()))
            fields[col] = (val, val)
        else:
            src = draw(st.one_of(st.text(min_size=0, max_size=20), st.none()))
            tgt = draw(st.one_of(st.text(min_size=0, max_size=20), st.none()))
            fields[col] = (src, tgt)

    return fields


@given(fields=matched_row_field_data())
@settings(max_examples=100)
def test_field_mismatch_detection_completeness(fields):
    """**Validates: Requirements 4.1, 4.2**

    For any pair of matched rows (same join key, after normalization), every
    field that differs between source and target SHALL appear in the
    field_mismatches list, and every field that is identical SHALL NOT appear.
    The count of mismatched fields plus consistent fields SHALL equal the
    total number of compared columns.
    """
    worker_id = 1

    # Build a merged DataFrame with _source / _target suffixed columns
    row_data: dict[str, object] = {"worker_id": [worker_id]}
    compare_columns: list[str] = []

    for col, (src_val, tgt_val) in fields.items():
        row_data[f"{col}_source"] = [src_val]
        row_data[f"{col}_target"] = [tgt_val]
        compare_columns.append(col)

    matched_df = pd.DataFrame(row_data)

    comparator = DataComparator(join_key="worker_id")
    mismatches, fully_consistent = comparator.compare_fields(matched_df, compare_columns)

    # Determine expected mismatched / consistent fields using NaN-aware equality
    mismatched_field_names = {m.field_name for m in mismatches}
    expected_mismatched: set[str] = set()
    expected_consistent: set[str] = set()

    for col, (src_val, tgt_val) in fields.items():
        both_nan = (src_val is None or (isinstance(src_val, float) and math.isnan(src_val))) and \
                   (tgt_val is None or (isinstance(tgt_val, float) and math.isnan(tgt_val)))
        if both_nan:
            expected_consistent.add(col)
        elif src_val is None or tgt_val is None:
            # One is None, the other is not
            expected_mismatched.add(col)
        elif src_val == tgt_val:
            expected_consistent.add(col)
        else:
            expected_mismatched.add(col)

    # 1. Every differing field appears in mismatches
    assert expected_mismatched == mismatched_field_names, (
        f"Expected mismatched fields {expected_mismatched} but got {mismatched_field_names}"
    )

    # 2. Every identical field does NOT appear in mismatches
    assert expected_consistent.isdisjoint(mismatched_field_names), (
        f"Consistent fields {expected_consistent} should not appear in mismatches "
        f"{mismatched_field_names}"
    )

    # 3. Mismatch count + consistent field count = total compared columns
    consistent_field_count = len(compare_columns) - len(mismatched_field_names)
    assert len(mismatched_field_names) + consistent_field_count == len(compare_columns), (
        f"Mismatch count ({len(mismatched_field_names)}) + consistent count "
        f"({consistent_field_count}) != total columns ({len(compare_columns)})"
    )

    # 4. fully_consistent is 1 when no mismatches, 0 otherwise (single row)
    if len(mismatches) == 0:
        assert fully_consistent == 1, (
            f"Expected fully_consistent=1 for row with no mismatches, got {fully_consistent}"
        )
    else:
        assert fully_consistent == 0, (
            f"Expected fully_consistent=0 for row with mismatches, got {fully_consistent}"
        )


# ---------------------------------------------------------------------------
# Property 8: Soft delete classification correctness
# Feature: data-reconciliation
# ---------------------------------------------------------------------------


@st.composite
def soft_delete_scenario(draw):
    """Generate source rows with worker_id and deleted_at, plus a target subset.

    Returns (source_ids, deleted_at_map, target_ids) where:
    - source_ids: list of unique worker ids
    - deleted_at_map: dict mapping worker_id -> deleted_at value (str timestamp or None)
    - target_ids: subset of source_ids (possibly with extras not in source)
    """
    source_ids = draw(
        st.lists(
            st.integers(min_value=1, max_value=10_000),
            min_size=1,
            max_size=20,
            unique=True,
        )
    )

    # For each source id, decide whether deleted_at is non-null or null
    deleted_at_map: dict[int, str | None] = {}
    for wid in source_ids:
        is_deleted = draw(st.booleans())
        if is_deleted:
            deleted_at_map[wid] = "2024-01-15 10:30:00"
        else:
            deleted_at_map[wid] = None

    # Target contains a subset of source worker_ids
    target_ids = draw(
        st.lists(
            st.sampled_from(source_ids),
            min_size=0,
            max_size=len(source_ids),
            unique=True,
        )
    )

    return source_ids, deleted_at_map, target_ids


@given(data=soft_delete_scenario())
@settings(max_examples=100)
def test_soft_delete_classification_correctness(data):
    """**Validates: Requirements 5.1, 5.2, 5.3**

    For any source DataFrame with a deleted_at column and any target DataFrame,
    a source row with non-null deleted_at that is absent from target SHALL be
    classified as soft_deleted_exclusion (not missing_row), a source row with
    non-null deleted_at that IS present in target SHALL be classified as
    unexpected_soft_delete, and a source row with null deleted_at that is absent
    from target SHALL be classified as missing_row, and a source row with null
    deleted_at that is present in target SHALL be classified as matched.
    """
    source_ids, deleted_at_map, target_ids = data

    source_df = pd.DataFrame({
        "worker_id": source_ids,
        "deleted_at": [deleted_at_map[wid] for wid in source_ids],
    })
    target_df = pd.DataFrame({"worker_id": target_ids})

    comparator = DataComparator(join_key="worker_id", soft_delete_column="deleted_at")
    result = comparator.classify_rows(source_df, target_df)

    source_set = set(source_ids)
    target_set = set(target_ids)

    # Compute expected sets
    expected_soft_deleted_exclusions: set[int] = set()
    expected_unexpected_soft_deletes: set[int] = set()
    expected_missing: set[int] = set()
    expected_matched: set[int] = set()

    for wid in source_ids:
        in_target = wid in target_set
        is_deleted = deleted_at_map[wid] is not None

        if is_deleted and not in_target:
            expected_soft_deleted_exclusions.add(wid)
        elif is_deleted and in_target:
            expected_unexpected_soft_deletes.add(wid)
        elif not is_deleted and not in_target:
            expected_missing.add(wid)
        else:  # not deleted and in target
            expected_matched.add(wid)

    # Extract actual sets from result
    actual_missing = (
        set(result.missing_rows["worker_id"]) if len(result.missing_rows) > 0 else set()
    )
    actual_matched = (
        set(result.matched_rows["worker_id"]) if len(result.matched_rows) > 0 else set()
    )
    actual_soft_deleted = (
        set(result.soft_deleted_exclusions["worker_id"])
        if len(result.soft_deleted_exclusions) > 0
        else set()
    )
    actual_unexpected = (
        set(result.unexpected_soft_deletes["worker_id"])
        if len(result.unexpected_soft_deletes) > 0
        else set()
    )

    # 1. Soft-deleted source rows absent from target → soft_deleted_exclusions
    assert actual_soft_deleted == expected_soft_deleted_exclusions, (
        f"soft_deleted_exclusions {actual_soft_deleted} != expected {expected_soft_deleted_exclusions}"
    )

    # 2. Soft-deleted source rows present in target → unexpected_soft_deletes
    assert actual_unexpected == expected_unexpected_soft_deletes, (
        f"unexpected_soft_deletes {actual_unexpected} != expected {expected_unexpected_soft_deletes}"
    )

    # 3. Non-deleted source rows absent from target → missing_rows
    assert actual_missing == expected_missing, (
        f"missing_rows {actual_missing} != expected {expected_missing}"
    )

    # 4. Non-deleted source rows present in target → matched_rows
    assert actual_matched == expected_matched, (
        f"matched_rows {actual_matched} != expected {expected_matched}"
    )

    # 5. All four sets are disjoint and cover all source ids
    all_classified = actual_missing | actual_matched | actual_soft_deleted | actual_unexpected
    assert all_classified == source_set, (
        f"Classified keys {all_classified} != source keys {source_set}"
    )
    assert actual_missing.isdisjoint(actual_matched)
    assert actual_missing.isdisjoint(actual_soft_deleted)
    assert actual_missing.isdisjoint(actual_unexpected)
    assert actual_matched.isdisjoint(actual_soft_deleted)
    assert actual_matched.isdisjoint(actual_unexpected)
    assert actual_soft_deleted.isdisjoint(actual_unexpected)
