"""Property-based tests for configuration validation.

Feature: data-reconciliation
Property 13: Invalid configuration raises descriptive error
Validates: Requirements 8.3
"""

from __future__ import annotations

import pytest
from hypothesis import given, settings, strategies as st

from reconcile.config import ConfigurationError, ReconciliationConfig


REQUIRED_FIELDS = ("source_path", "target_path", "join_key")

# Strategy for invalid values: None or empty/whitespace strings
invalid_values = st.one_of(
    st.none(),
    st.just(""),
    st.from_regex(r"[ \t\n]+", fullmatch=True),
)

# Strategy for valid non-empty strings (used for the fields that remain valid)
valid_strings = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N", "P")),
    min_size=1,
).filter(lambda s: s.strip())


@given(
    field_index=st.integers(min_value=0, max_value=len(REQUIRED_FIELDS) - 1),
    bad_value=invalid_values,
    good_values=st.tuples(valid_strings, valid_strings, valid_strings),
)
@settings(max_examples=100)
def test_invalid_config_raises_descriptive_error(
    field_index: int,
    bad_value,
    good_values: tuple[str, str, str],
):
    """**Validates: Requirements 8.3**

    For any ReconciliationConfig where a required field (source_path,
    target_path, join_key) is set to None or empty/whitespace string,
    constructing the config SHALL raise ConfigurationError whose message
    contains the name of the missing field.
    """
    kwargs = {
        "source_path": good_values[0],
        "target_path": good_values[1],
        "join_key": good_values[2],
    }

    target_field = REQUIRED_FIELDS[field_index]
    kwargs[target_field] = bad_value

    with pytest.raises(ConfigurationError, match=target_field):
        ReconciliationConfig(**kwargs)
