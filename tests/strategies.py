"""Hypothesis custom strategies for property-based testing."""

from hypothesis import strategies as st


# Strategy for generating valid PascalCase column names
def pascal_case_names():
    """Generate valid PascalCase identifiers (e.g., 'WorkerName', 'TradeId')."""
    word = st.from_regex(r"[A-Z][a-z]{1,8}", fullmatch=True)
    return st.lists(word, min_size=1, max_size=3).map("".join)


# Strategy for generating valid snake_case column names
def snake_case_names():
    """Generate valid snake_case identifiers (e.g., 'worker_name', 'trade_id')."""
    word = st.from_regex(r"[a-z]{1,8}", fullmatch=True)
    return st.lists(word, min_size=1, max_size=3).map("_".join)


# Strategy for generating UUID strings with specified casing
def uuid_strings():
    """Generate random UUID-formatted strings with mixed casing."""
    hex_char = st.sampled_from("0123456789abcdefABCDEF")
    def build_uuid(chars):
        s = "".join(chars)
        return f"{s[:8]}-{s[8:12]}-{s[12:16]}-{s[16:20]}-{s[20:32]}"
    return st.lists(hex_char, min_size=32, max_size=32).map(build_uuid)


# Strategy for generating null-like values
def null_like_values():
    """Generate values that should be coalesced to None/NaN."""
    return st.one_of(
        st.just(""),
        st.just("NULL"),
        st.from_regex(r"[ \t]+", fullmatch=True),  # whitespace-only
    )
