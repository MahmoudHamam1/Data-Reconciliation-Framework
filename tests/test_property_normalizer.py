"""Property-based tests for the Normalizer component.

Feature: data-reconciliation, Property 2: PascalCase to snake_case normalization
"""

from __future__ import annotations

import pandas as pd
from hypothesis import given, settings, strategies as st

from reconcile.normalizer import Normalizer, _pascal_to_snake
from tests.strategies import null_like_values, pascal_case_names, uuid_strings


@given(
    column_names=st.lists(
        pascal_case_names(),
        min_size=1,
        max_size=10,
        unique=True,
    ),
)
@settings(max_examples=100)
def test_pascal_to_snake_case_normalization(column_names: list[str]):
    """**Validates: Requirements 2.1**

    For any DataFrame with PascalCase column names, after applying the
    rename_columns_to_snake_case normalizer, every resulting column name
    SHALL match the expected snake_case equivalent (e.g., 'WorkerName' →
    'worker_name'), and the number of columns SHALL remain unchanged.
    """
    df = pd.DataFrame({name: [1] for name in column_names})
    normalizer = Normalizer(rules=[])

    result = normalizer.rename_columns_to_snake_case(df)

    # Column count is preserved
    assert len(result.columns) == len(df.columns)

    for original, converted in zip(column_names, result.columns):
        # Every column matches the expected snake_case conversion
        assert converted == _pascal_to_snake(original)

        # Result is lowercase
        assert converted == converted.lower()

        # Result contains only lowercase letters, digits, and underscores
        assert all(c.islower() or c.isdigit() or c == "_" for c in converted)

        # No leading or trailing underscores
        assert not converted.startswith("_")
        assert not converted.endswith("_")

        # No double underscores
        assert "__" not in converted


@given(uuid_value=uuid_strings())
@settings(max_examples=100)
def test_uuid_lowercase_normalization(uuid_value: str):
    """**Validates: Requirements 2.2**

    Feature: data-reconciliation, Property 3: UUID lowercase normalization

    For any UUID string (regardless of original casing — upper, lower, or
    mixed), after applying the lowercase_uuids normalizer, the result SHALL
    equal the original UUID converted to lowercase, and the result SHALL
    still be a valid UUID (8-4-4-4-12 hex pattern).
    """
    import re

    df = pd.DataFrame({"id": [uuid_value]})
    normalizer = Normalizer(rules=[])

    result = normalizer.lowercase_uuids(df, uuid_columns=["id"])
    result_value = result["id"].iloc[0]

    # Result equals original lowercased
    assert result_value == uuid_value.lower()

    # Result is still a valid UUID format (8-4-4-4-12 hex)
    uuid_pattern = re.compile(
        r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    assert uuid_pattern.match(result_value), f"Not a valid UUID: {result_value}"


@given(null_value=null_like_values())
@settings(max_examples=100)
def test_null_coalescing_normalization(null_value: str):
    """**Validates: Requirements 2.3, 2.4, 2.5, 2.6**

    Feature: data-reconciliation, Property 4: NULL coalescing normalization

    For any string that is empty, composed entirely of whitespace characters,
    or equal to the literal 'NULL', after applying the coalesce_nulls
    normalizer, the result SHALL be Python None (NaN in pandas). Conversely,
    for any string that is none of these, the result SHALL be unchanged.
    """
    df = pd.DataFrame({"col": [null_value]})
    normalizer = Normalizer(rules=[])

    result = normalizer.coalesce_nulls(df)
    result_value = result["col"].iloc[0]

    # Null-like values must become NaN
    assert pd.isna(result_value), (
        f"Expected NaN for null-like value {null_value!r}, got {result_value!r}"
    )


# ---------------------------------------------------------------------------
# Property 5: Non-null non-UUID value preservation
# Feature: data-reconciliation, Property 5: Non-null non-UUID value preservation
# ---------------------------------------------------------------------------

import re as _re

_UUID_RE = _re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _is_null_like(v: str) -> bool:
    return v == "" or v.strip() == "" or v == "NULL"


def _is_uuid(v: str) -> bool:
    return bool(_UUID_RE.match(v))


# Strategy: text with at least one non-whitespace char, not "NULL", not UUID
_non_null_non_uuid = (
    st.text(min_size=1)
    .filter(lambda s: not _is_null_like(s))
    .filter(lambda s: not _is_uuid(s))
)


@given(value=_non_null_non_uuid)
@settings(max_examples=100)
def test_non_null_non_uuid_value_preservation(value: str):
    """**Validates: Requirements 2.6**

    Feature: data-reconciliation, Property 5: Non-null non-UUID value preservation

    For any value that is not null-like (not empty, not whitespace-only, not
    'NULL' string) and not a UUID, after applying all normalization rules,
    the value SHALL be identical to the original.
    """
    from reconcile.config import NormalizationRule

    # Place the value in a column that is NOT in the uuid_columns list
    df = pd.DataFrame({"data_col": [value]})

    # Build a normalizer with all rules enabled
    rules = [
        NormalizationRule(name="coalesce_nulls", enabled=True),
        NormalizationRule(
            name="lowercase_uuids",
            enabled=True,
            params={"uuid_columns": ["other_col"]},  # different column
        ),
    ]
    normalizer = Normalizer(rules=rules)
    result = normalizer.normalize(df, is_source=True)

    result_value = result["data_col"].iloc[0]
    assert result_value == value, (
        f"Value was modified: original={value!r}, result={result_value!r}"
    )
