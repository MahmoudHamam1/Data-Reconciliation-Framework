"""Data comparator for row-level and field-level comparison between datasets."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from reconcile.schema_comparator import SchemaResult


@dataclass
class RowClassification:
    """Result of classifying rows between source and target."""

    missing_rows: pd.DataFrame  # in source, not in target
    orphaned_rows: pd.DataFrame  # in target, not in source
    matched_rows: pd.DataFrame  # in both (merged)
    soft_deleted_exclusions: pd.DataFrame  # soft-deleted in source, absent from target (expected)
    unexpected_soft_deletes: pd.DataFrame  # soft-deleted in source, present in target (unexpected)


@dataclass
class FieldMismatch:
    """A single field-level difference between matched rows."""

    worker_id: Any
    field_name: str
    source_value: Any
    target_value: Any


@dataclass
class PreNormalizationInfo:
    """Tracks discrepancies detected before normalization."""

    naming_convention_diffs: list[tuple[str, str]] = field(default_factory=list)  # (source_col, target_col)
    uuid_casing_columns: list[str] = field(default_factory=list)  # columns with UUID casing diffs
    null_handling_fields: list[dict] = field(default_factory=list)  # {worker_id, field, source_val, target_val}


@dataclass
class UUIDValidationFailure:
    """A single UUID validation failure."""

    row_id: Any  # join key value for the row
    column: str  # column name containing the invalid UUID
    value: str  # the invalid UUID value
    reason: str  # "non_hex_characters" | "invalid_length" | "invalid_format"


@dataclass
class ValidationResult:
    """Aggregated validation results from pre-comparison checks."""

    uuid_failures: list[UUIDValidationFailure] = field(default_factory=list)
    intra_null_inconsistencies: list[dict] = field(default_factory=list)
    pattern_violations: list[dict] = field(default_factory=list)


@dataclass
class ComparisonResult:
    """Full comparison result combining schema, row, and field analysis."""

    schema_result: SchemaResult
    row_classification: RowClassification
    field_mismatches: list[FieldMismatch]
    fully_consistent_count: int
    pre_normalization_info: PreNormalizationInfo = field(default_factory=PreNormalizationInfo)
    validation_result: ValidationResult = field(default_factory=ValidationResult)

    @dataclass
    class PreNormalizationInfo:
        """Tracks discrepancies detected before normalization."""

        naming_convention_diffs: list[tuple[str, str]] = field(default_factory=list)  # (source_col, target_col)
        uuid_casing_columns: list[str] = field(default_factory=list)  # columns with UUID casing diffs
        null_handling_fields: list[dict] = field(default_factory=list)  # {worker_id, field, source_val, target_val}



class DataComparator:
    """Compares row-level and field-level data between source and target DataFrames."""

    def __init__(self, join_key: str, soft_delete_column: str | None = None):
        self.join_key = join_key
        self.soft_delete_column = soft_delete_column

    def classify_rows(
        self, source_df: pd.DataFrame, target_df: pd.DataFrame
    ) -> RowClassification:
        """Classify rows as missing, orphaned, matched, or soft-deleted.

        Uses an outer merge on the join key with an indicator column to
        partition rows into left_only (missing from target), right_only
        (orphaned in target), and both (matched).

        When ``soft_delete_column`` is configured:
        - Source rows absent from target with non-null soft delete value
          are reclassified as soft-deleted exclusions instead of missing.
        - Matched rows where the source has a non-null soft delete value
          are reclassified as unexpected soft deletes.
        """
        key = self.join_key

        # Determine source and target column sets (excluding the join key)
        source_cols = [c for c in source_df.columns if c != key]
        target_cols = [c for c in target_df.columns if c != key]

        # Add suffixes to disambiguate overlapping column names in the merge
        merged = pd.merge(
            source_df,
            target_df,
            on=key,
            how="outer",
            indicator=True,
            suffixes=("_source", "_target"),
        )

        left_only = merged[merged["_merge"] == "left_only"].copy()
        right_only = merged[merged["_merge"] == "right_only"].copy()
        both = merged[merged["_merge"] == "both"].copy()

        # Build empty DataFrames for soft-delete buckets
        soft_deleted_exclusions = pd.DataFrame(columns=left_only.columns)
        unexpected_soft_deletes = pd.DataFrame(columns=both.columns)

        if self.soft_delete_column is not None:
            sd_col = self.soft_delete_column

            # Determine the actual column name in the merged frame.
            # If the soft delete column exists only in source (common case),
            # the merge may have suffixed it.
            sd_col_merged = sd_col
            if sd_col_merged not in merged.columns:
                sd_col_merged = f"{sd_col}_source"
            if sd_col_merged not in merged.columns:
                # Column not present at all — skip soft-delete handling
                sd_col_merged = None

            if sd_col_merged is not None:
                # --- Missing rows: split into genuine missing vs soft-deleted exclusions ---
                if len(left_only) > 0:
                    is_soft_deleted = left_only[sd_col_merged].notna()
                    soft_deleted_exclusions = left_only[is_soft_deleted].copy()
                    left_only = left_only[~is_soft_deleted].copy()

                # --- Matched rows: split out unexpected soft deletes ---
                if len(both) > 0:
                    is_soft_deleted_match = both[sd_col_merged].notna()
                    unexpected_soft_deletes = both[is_soft_deleted_match].copy()
                    both = both[~is_soft_deleted_match].copy()

        # Drop the merge indicator before returning
        for df in (left_only, right_only, both, soft_deleted_exclusions, unexpected_soft_deletes):
            if "_merge" in df.columns:
                df.drop(columns=["_merge"], inplace=True)

        return RowClassification(
            missing_rows=left_only,
            orphaned_rows=right_only,
            matched_rows=both,
            soft_deleted_exclusions=soft_deleted_exclusions,
            unexpected_soft_deletes=unexpected_soft_deletes,
        )

    def compare_fields(
        self, matched_df: pd.DataFrame, compare_columns: list[str]
    ) -> tuple[list[FieldMismatch], int]:
        """Compare field values for matched rows.

        For each matched row, compares source and target values for every
        column in ``compare_columns``. Uses NaN-aware equality so that two
        NaN values are considered equal.

        Args:
            matched_df: Merged DataFrame of matched rows (contains
                ``<col>_source`` and ``<col>_target`` columns).
            compare_columns: Column names to compare (base names without
                suffixes).

        Returns:
            A tuple of (list of FieldMismatch objects, count of fully
            consistent rows).
        """
        key = self.join_key
        mismatches: list[FieldMismatch] = []
        fully_consistent = 0

        for _, row in matched_df.iterrows():
            row_has_mismatch = False
            for col in compare_columns:
                src_col = f"{col}_source"
                tgt_col = f"{col}_target"

                # If the column wasn't duplicated (same name in both sides
                # and not the join key), it appears without suffix.
                if src_col not in matched_df.columns:
                    src_col = col
                if tgt_col not in matched_df.columns:
                    tgt_col = col

                src_val = row.get(src_col)
                tgt_val = row.get(tgt_col)

                # NaN-aware comparison: both NaN → equal
                if _values_equal(src_val, tgt_val):
                    continue

                mismatches.append(
                    FieldMismatch(
                        worker_id=row[key],
                        field_name=col,
                        source_value=src_val,
                        target_value=tgt_val,
                    )
                )
                row_has_mismatch = True

            if not row_has_mismatch:
                fully_consistent += 1

        return mismatches, fully_consistent

    def run(
        self,
        source_df: pd.DataFrame,
        target_df: pd.DataFrame,
        schema_result: SchemaResult,
    ) -> ComparisonResult:
        """Execute full comparison: classify rows then compare fields.

        Args:
            source_df: Normalized source DataFrame.
            target_df: Normalized target DataFrame.
            schema_result: Schema comparison result used to determine which
                columns to compare at the field level.

        Returns:
            A ``ComparisonResult`` combining schema, row classification,
            field mismatches, and fully consistent count.
        """
        row_classification = self.classify_rows(source_df, target_df)

        # Determine columns to compare: only those matched in both systems,
        # excluding the join key itself.
        compare_columns = [
            target_col
            for _src_col, target_col in schema_result.matched_columns
            if target_col != self.join_key
        ]

        mismatches, consistent_count = self.compare_fields(
            row_classification.matched_rows, compare_columns
        )

        return ComparisonResult(
            schema_result=schema_result,
            row_classification=row_classification,
            field_mismatches=mismatches,
            fully_consistent_count=consistent_count,
        )


def _values_equal(a: Any, b: Any) -> bool:
    """NaN-aware equality check. Two NaN/None values are considered equal."""
    # Both are NaN/None
    if pd.isna(a) and pd.isna(b):
        return True
    # One is NaN/None but not the other
    if pd.isna(a) or pd.isna(b):
        return False
    return a == b
