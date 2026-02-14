"""Schema comparator for detecting structural differences between source and target."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SchemaResult:
    """Result of comparing schema structure between source and target."""

    matched_columns: list[tuple[str, str]]  # (source_col, target_col) pairs
    missing_from_target: list[str]  # columns in source but not target
    extra_in_target: list[str]  # columns in target but not source
    naming_mismatches: list[tuple[str, str]]  # (source_name, target_name) convention diffs


class SchemaComparator:
    """Detects structural differences between source and target schemas."""

    def compare(
        self,
        source_columns: list[str],
        target_columns: list[str],
        column_mapping: dict[str, str | None],
    ) -> SchemaResult:
        """Compare schema structure between source and target.

        Args:
            source_columns: Column names from the source system.
            target_columns: Column names from the target system.
            column_mapping: Maps source column names to target column names.
                A value of ``None`` means the source column has no target equivalent.

        Returns:
            A ``SchemaResult`` describing matched, missing, extra columns and
            naming convention mismatches.
        """
        matched: list[tuple[str, str]] = []
        missing: list[str] = []
        naming_mismatches: list[tuple[str, str]] = []

        target_set = set(target_columns)
        accounted_target: set[str] = set()

        for src_col in source_columns:
            if src_col in column_mapping:
                mapped = column_mapping[src_col]
                if mapped is None:
                    # Explicitly no target equivalent
                    missing.append(src_col)
                elif mapped in target_set:
                    matched.append((src_col, mapped))
                    accounted_target.add(mapped)
                    if src_col != mapped:
                        naming_mismatches.append((src_col, mapped))
                else:
                    # Mapping points to a target column that doesn't exist
                    missing.append(src_col)
            else:
                # No mapping entry — try direct match in target
                if src_col in target_set:
                    matched.append((src_col, src_col))
                    accounted_target.add(src_col)
                else:
                    missing.append(src_col)

        extra = [col for col in target_columns if col not in accounted_target]

        return SchemaResult(
            matched_columns=matched,
            missing_from_target=missing,
            extra_in_target=extra,
            naming_mismatches=naming_mismatches,
        )
