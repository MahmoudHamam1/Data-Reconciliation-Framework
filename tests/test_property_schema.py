"""Property-based tests for schema comparison partitioning.

Feature: data-reconciliation
Property 1: Schema comparison partitions all columns
Validates: Requirements 1.1, 1.2, 1.3, 1.4
"""

from __future__ import annotations

from hypothesis import given, settings, strategies as st

from reconcile.schema_comparator import SchemaComparator


# Strategy: unique column name lists for source and target
col_name = st.from_regex(r"[a-zA-Z][a-zA-Z0-9_]{0,12}", fullmatch=True)
unique_col_names = st.lists(col_name, min_size=0, max_size=10, unique=True)


@st.composite
def source_target_and_mapping(draw):
    """Generate random source columns, target columns, and a partial mapping.

    The mapping maps each source column to either a target column or None.
    Some source columns may have no mapping entry (direct-match path).
    """
    source_cols = draw(unique_col_names)
    target_cols = draw(unique_col_names)

    mapping: dict[str, str | None] = {}
    for src in source_cols:
        # Decide whether this source col gets a mapping entry
        has_entry = draw(st.booleans())
        if not has_entry:
            continue
        # Pick a mapping target: either a real target col, None, or a random name
        choice = draw(st.sampled_from(["target_col", "none", "random"]))
        if choice == "target_col" and target_cols:
            mapping[src] = draw(st.sampled_from(target_cols))
        elif choice == "none":
            mapping[src] = None
        else:
            mapping[src] = draw(col_name)

    return source_cols, target_cols, mapping


@given(data=source_target_and_mapping())
@settings(max_examples=100)
def test_schema_comparison_partitions_all_columns(data):
    """**Validates: Requirements 1.1, 1.2, 1.3, 1.4**

    For any two column lists (source and target) and a column mapping,
    the SchemaResult SHALL partition every column into exactly one of:
    matched, missing_from_target, or extra_in_target, such that the union
    of all three sets equals the union of all source and target column
    names, and no column appears in more than one set.
    """
    source_cols, target_cols, column_mapping = data
    comparator = SchemaComparator()
    result = comparator.compare(source_cols, target_cols, column_mapping)

    # Extract the sets from the result
    matched_source = [s for s, _ in result.matched_columns]
    matched_target = [t for _, t in result.matched_columns]
    missing = result.missing_from_target
    extra = result.extra_in_target

    # --- Every source column appears in exactly one of matched (source side) or missing_from_target ---
    source_in_matched = set(matched_source)
    source_in_missing = set(missing)

    # Their union covers all source columns
    assert source_in_matched | source_in_missing == set(source_cols), (
        f"Not all source columns accounted for. "
        f"source={source_cols}, matched_src={matched_source}, missing={missing}"
    )
    # No overlap
    assert source_in_matched.isdisjoint(source_in_missing), (
        f"Source column appears in both matched and missing: "
        f"{source_in_matched & source_in_missing}"
    )

    # --- Every target column appears in exactly one of matched (target side) or extra_in_target ---
    target_in_matched = set(matched_target)
    target_in_extra = set(extra)

    # Their union covers all target columns
    assert target_in_matched | target_in_extra == set(target_cols), (
        f"Not all target columns accounted for. "
        f"target={target_cols}, matched_tgt={matched_target}, extra={extra}"
    )
    # No overlap
    assert target_in_matched.isdisjoint(target_in_extra), (
        f"Target column appears in both matched and extra: "
        f"{target_in_matched & target_in_extra}"
    )

    # --- No column appears in more than one set (cross-check) ---
    # Source side: each source col is in exactly one bucket, so counts match
    assert len(matched_source) + len(missing) == len(source_cols)

    # Target side: multiple source cols may map to the same target col,
    # so matched_target can have duplicates. The partition property holds
    # at the *set* level — every distinct target col is in exactly one of
    # matched or extra.
    assert len(target_in_matched) + len(target_in_extra) == len(set(target_cols))
