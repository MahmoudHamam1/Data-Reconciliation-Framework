"""Reconciliation engine — orchestrates the full pipeline."""

from __future__ import annotations

import logging
from typing import Iterator

import pandas as pd

from reconcile.config import ReconciliationConfig, NormalizationRule
from reconcile.data_comparator import (
    ComparisonResult,
    DataComparator,
    FieldMismatch,
    PreNormalizationInfo,
    RowClassification,
    ValidationResult,
)
from reconcile.loader import Loader
from reconcile.normalizer import Normalizer, _pascal_to_snake
from reconcile.reporter import DiscrepancyReport, Reporter
from reconcile.schema_comparator import SchemaComparator, SchemaResult

logger = logging.getLogger(__name__)


class ReconciliationEngine:
    """Orchestrates the full Load → Normalize → Compare → Report pipeline."""

    def __init__(self, config: ReconciliationConfig) -> None:
        self.config = config
        self.loader = Loader()
        self.normalizer = Normalizer(config.normalization_rules)
        self.schema_comparator = SchemaComparator()

        # Normalize the soft_delete_column name so it matches post-normalization columns
        normalized_sd_col = (
            _pascal_to_snake(config.soft_delete_column)
            if config.soft_delete_column
            else None
        )
        self.data_comparator = DataComparator(
            config.join_key, normalized_sd_col
        )
        self.reporter = Reporter()
        self._normalized_soft_delete_column = normalized_sd_col

    def _build_post_normalization_mapping(
        self, source_columns: list[str], target_columns: list[str]
    ) -> dict[str, str | None]:
        """Build a column mapping for post-normalization (snake_case) columns.

        After normalization both sides are snake_case, so matched columns map
        to themselves. Columns only in source get mapped to ``None``.
        """
        target_set = set(target_columns)
        mapping: dict[str, str | None] = {}
        for col in source_columns:
            if col in target_set:
                mapping[col] = col
            else:
                mapping[col] = None
        return mapping

    def _detect_pre_normalization_info(
        self,
        raw_source_path: str,
        raw_target_path: str,
    ) -> PreNormalizationInfo:
        """Detect discrepancies that normalization will mask.
        
        Loads raw data with keep_default_na=False to preserve "NULL" strings.
        """
        # Load with keep_default_na=False to preserve "NULL" strings
        raw_source_df = pd.read_csv(raw_source_path, keep_default_na=False)
        raw_target_df = pd.read_csv(raw_target_path, keep_default_na=False)
        
        info = PreNormalizationInfo()

        # 1. Naming convention differences (PascalCase vs snake_case)
        raw_src_cols = raw_source_df.columns.tolist()
        raw_tgt_cols = raw_target_df.columns.tolist()
        for src_col in raw_src_cols:
            snake = _pascal_to_snake(src_col)
            if src_col != snake and snake in raw_tgt_cols:
                info.naming_convention_diffs.append((src_col, snake))

        # 2. UUID casing differences
        uuid_rule = next(
            (r for r in self.config.normalization_rules
             if r.name == "lowercase_uuids" and r.enabled),
            None,
        )
        if uuid_rule:
            uuid_cols = uuid_rule.params.get("uuid_columns", [])
            for col in uuid_cols:
                # Find the column in source (may be PascalCase)
                src_col_name = None
                for sc in raw_src_cols:
                    if _pascal_to_snake(sc) == col:
                        src_col_name = sc
                        break
                tgt_col_name = col if col in raw_tgt_cols else None
                if src_col_name and tgt_col_name:
                    # Check if any values differ in casing
                    src_vals = raw_source_df[src_col_name].dropna().astype(str)
                    tgt_vals = raw_target_df[tgt_col_name].dropna().astype(str)
                    if any(v != v.lower() for v in src_vals) or any(v != v.lower() for v in tgt_vals):
                        has_casing_diff = any(
                            v.lower() != v for v in src_vals
                        ) and any(
                            v == v.lower() for v in tgt_vals
                        )
                        if has_casing_diff:
                            info.uuid_casing_columns.append(col)

        # 3. NULL handling differences — detect "NULL" strings in source
        #    that correspond to empty/NaN in target for matched rows,
        #    or "NULL" strings in source for any row (systemic pattern)
        join_key_src = None
        join_key_tgt = self.config.join_key
        for sc in raw_src_cols:
            if _pascal_to_snake(sc) == join_key_tgt:
                join_key_src = sc
                break
        if join_key_src and join_key_tgt in raw_tgt_cols:
            src_keys = set(raw_source_df[join_key_src].dropna().astype(int))
            tgt_keys = set(raw_target_df[join_key_tgt].dropna().astype(int))
            common_keys = src_keys & tgt_keys
            for key_val in common_keys:
                src_row = raw_source_df[raw_source_df[join_key_src] == key_val].iloc[0]
                tgt_row = raw_target_df[raw_target_df[join_key_tgt] == key_val].iloc[0]
                for sc in raw_src_cols:
                    snake = _pascal_to_snake(sc)
                    if snake == join_key_tgt:
                        continue
                    if snake not in raw_tgt_cols:
                        continue
                    src_val = src_row[sc]
                    tgt_val = tgt_row[snake]
                    # Check if source has "NULL" string and target has empty/NaN
                    src_is_null_str = isinstance(src_val, str) and src_val.strip() == "NULL"
                    tgt_is_empty = pd.isna(tgt_val) or (isinstance(tgt_val, str) and tgt_val.strip() == "")
                    if src_is_null_str and tgt_is_empty:
                        info.null_handling_fields.append({
                            "worker_id": key_val,
                            "field": snake,
                            "source_value": src_val,
                            "target_value": tgt_val,
                        })

            # Also check source-only rows for "NULL" string patterns
            # (e.g., soft-deleted rows that still show the systemic issue)
            source_only_keys = src_keys - tgt_keys
            for key_val in source_only_keys:
                src_row = raw_source_df[raw_source_df[join_key_src] == key_val].iloc[0]
                for sc in raw_src_cols:
                    snake = _pascal_to_snake(sc)
                    if snake == join_key_tgt:
                        continue
                    src_val = src_row[sc]
                    if isinstance(src_val, str) and src_val.strip() == "NULL":
                        info.null_handling_fields.append({
                            "worker_id": key_val,
                            "field": snake,
                            "source_value": src_val,
                            "target_value": "N/A (row not in target)",
                        })

        return info

    def _run_validation(
        self,
        raw_source_path: str,
        raw_target_path: str,
    ) -> ValidationResult:
        """Run UUID, intra-NULL, and pattern validation on raw data."""
        raw_source_df = pd.read_csv(raw_source_path, keep_default_na=False)
        raw_target_df = pd.read_csv(raw_target_path, keep_default_na=False)

        result = ValidationResult()

        # Normalize column names for source to match join key
        src_cols = raw_source_df.columns.tolist()
        join_key_src = None
        for sc in src_cols:
            if _pascal_to_snake(sc) == self.config.join_key:
                join_key_src = sc
                break

        # 1. UUID validation on both datasets
        uuid_rule = next(
            (r for r in self.config.normalization_rules
             if r.name == "lowercase_uuids" and r.enabled),
            None,
        )
        if uuid_rule:
            uuid_cols = uuid_rule.params.get("uuid_columns", [])
            # Source: find PascalCase equivalents
            for col in uuid_cols:
                src_col_name = None
                for sc in src_cols:
                    if _pascal_to_snake(sc) == col:
                        src_col_name = sc
                        break
                if src_col_name and join_key_src:
                    failures = self.normalizer.validate_uuids(
                        raw_source_df, [src_col_name], join_key_src
                    )
                    for f in failures:
                        f.column = col  # normalize column name
                    result.uuid_failures.extend(failures)
            # Target: columns already snake_case
            tgt_uuid_cols = [c for c in uuid_cols if c in raw_target_df.columns]
            if tgt_uuid_cols:
                failures = self.normalizer.validate_uuids(
                    raw_target_df, tgt_uuid_cols, self.config.join_key
                )
                result.uuid_failures.extend(failures)

        # 2. Intra-NULL consistency on both datasets
        if join_key_src:
            src_inconsistencies = self.normalizer.detect_intra_null_inconsistency(
                raw_source_df, join_key_src
            )
            for inc in src_inconsistencies:
                inc["dataset"] = "source"
                inc["field"] = _pascal_to_snake(inc["field"]) if inc["field"] in src_cols else inc["field"]
            result.intra_null_inconsistencies.extend(src_inconsistencies)

        tgt_inconsistencies = self.normalizer.detect_intra_null_inconsistency(
            raw_target_df, self.config.join_key
        )
        for inc in tgt_inconsistencies:
            inc["dataset"] = "target"
        result.intra_null_inconsistencies.extend(tgt_inconsistencies)

        # 3. Pattern validation using configured field_validation_rules
        if self.config.field_validation_rules:
            rules_as_dicts = [
                {"column": r.column, "type": r.type, "pattern": r.pattern}
                for r in self.config.field_validation_rules
            ]
            # Validate source (with PascalCase column mapping)
            src_renamed = raw_source_df.rename(
                columns={c: _pascal_to_snake(c) for c in src_cols}
            )
            src_jk = _pascal_to_snake(join_key_src) if join_key_src else self.config.join_key
            src_violations = self.normalizer.validate_patterns(
                src_renamed, rules_as_dicts, src_jk
            )
            for v in src_violations:
                v["dataset"] = "source"
            result.pattern_violations.extend(src_violations)

            # Validate target
            tgt_violations = self.normalizer.validate_patterns(
                raw_target_df, rules_as_dicts, self.config.join_key
            )
            for v in tgt_violations:
                v["dataset"] = "target"
            result.pattern_violations.extend(tgt_violations)

        return result

    def run(self) -> DiscrepancyReport:
        """Execute the full reconciliation pipeline in memory."""
        # 1. Load
        source_df = self.loader.load_full(self.config.source_path)
        target_df = self.loader.load_full(self.config.target_path)

        # 1.5 Detect pre-normalization discrepancies
        pre_norm_info = self._detect_pre_normalization_info(
            self.config.source_path, self.config.target_path
        )

        # 2. Normalize
        source_df = self.normalizer.normalize(source_df, is_source=True)
        target_df = self.normalizer.normalize(target_df, is_source=False)

        # 3. Schema comparison (post-normalization, both snake_case)
        mapping = self._build_post_normalization_mapping(
            source_df.columns.tolist(), target_df.columns.tolist()
        )
        schema_result = self.schema_comparator.compare(
            source_df.columns.tolist(), target_df.columns.tolist(), mapping
        )

        # 4. Data comparison
        comparison_result = self.data_comparator.run(
            source_df, target_df, schema_result
        )

        # Attach pre-normalization info
        comparison_result.pre_normalization_info = pre_norm_info

        # 4.5 Run validation checks
        validation = self._run_validation(
            self.config.source_path, self.config.target_path
        )
        comparison_result.validation_result = validation

        # 5. Report
        return self.reporter.build_report(comparison_result, self.config)

    def run_chunked(self) -> DiscrepancyReport:
        """Execute reconciliation in chunks for large datasets.

        Loads the target fully (it's the reference), then streams the source
        in chunks. Schema comparison is done once on the first chunk. Row
        classification and field comparison are accumulated across all chunks,
        then a combined report is generated.
        """
        # 1. Load target fully (raw for pre-normalization detection)
        raw_target_df = self.loader.load_full(self.config.target_path)

        # Detect pre-normalization discrepancies using raw file paths
        pre_norm_info = self._detect_pre_normalization_info(
            self.config.source_path, self.config.target_path
        )

        # Normalize target
        target_df = self.normalizer.normalize(raw_target_df, is_source=False)
        del raw_target_df

        # 2. Stream source in chunks
        source_chunks: Iterator[pd.DataFrame] = self.loader.load(
            self.config.source_path, chunk_size=self.config.chunk_size
        )

        schema_result: SchemaResult | None = None

        # Accumulators
        all_missing: list[pd.DataFrame] = []
        all_orphaned: list[pd.DataFrame] = []
        all_soft_deleted_exclusions: list[pd.DataFrame] = []
        all_unexpected_soft_deletes: list[pd.DataFrame] = []
        all_field_mismatches: list[FieldMismatch] = []
        total_consistent = 0

        # Track which target keys have been matched by any source chunk
        matched_target_keys: set = set()

        for chunk in source_chunks:
            # Normalize the source chunk
            chunk = self.normalizer.normalize(chunk, is_source=True)

            # Schema comparison on first chunk only
            if schema_result is None:
                mapping = self._build_post_normalization_mapping(
                    chunk.columns.tolist(), target_df.columns.tolist()
                )
                schema_result = self.schema_comparator.compare(
                    chunk.columns.tolist(), target_df.columns.tolist(), mapping
                )

            # Run data comparison for this chunk against the full target
            chunk_result = self.data_comparator.run(
                chunk, target_df, schema_result
            )

            rc = chunk_result.row_classification

            # Accumulate missing rows (source-only)
            if len(rc.missing_rows) > 0:
                all_missing.append(rc.missing_rows)

            # Accumulate soft-delete classifications
            if len(rc.soft_deleted_exclusions) > 0:
                all_soft_deleted_exclusions.append(rc.soft_deleted_exclusions)
            if len(rc.unexpected_soft_deletes) > 0:
                all_unexpected_soft_deletes.append(rc.unexpected_soft_deletes)

            # Track matched target keys to compute true orphans later
            matched_keys_in_chunk = set(
                rc.matched_rows[self.config.join_key].tolist()
            ) if len(rc.matched_rows) > 0 else set()
            matched_target_keys.update(matched_keys_in_chunk)

            # Also track keys from unexpected soft deletes (they are in target)
            if len(rc.unexpected_soft_deletes) > 0:
                usd_keys = set(
                    rc.unexpected_soft_deletes[self.config.join_key].tolist()
                )
                matched_target_keys.update(usd_keys)

            # Accumulate field mismatches and consistent counts
            all_field_mismatches.extend(chunk_result.field_mismatches)
            total_consistent += chunk_result.fully_consistent_count

        # If no chunks were processed (empty source), do schema comparison on empty
        if schema_result is None:
            schema_result = self.schema_comparator.compare(
                [], target_df.columns.tolist(), {}
            )

        # Compute true orphaned rows: target rows not matched by any source chunk
        all_target_keys = set(target_df[self.config.join_key].tolist())
        orphan_keys = all_target_keys - matched_target_keys
        if orphan_keys:
            orphaned_df = target_df[
                target_df[self.config.join_key].isin(orphan_keys)
            ].copy()
        else:
            orphaned_df = pd.DataFrame(columns=target_df.columns)

        # Combine accumulated DataFrames
        combined_missing = (
            pd.concat(all_missing, ignore_index=True)
            if all_missing
            else pd.DataFrame()
        )
        combined_sd_exclusions = (
            pd.concat(all_soft_deleted_exclusions, ignore_index=True)
            if all_soft_deleted_exclusions
            else pd.DataFrame()
        )
        combined_usd = (
            pd.concat(all_unexpected_soft_deletes, ignore_index=True)
            if all_unexpected_soft_deletes
            else pd.DataFrame()
        )

        # Build a combined RowClassification
        combined_row_cls = RowClassification(
            missing_rows=combined_missing,
            orphaned_rows=orphaned_df,
            matched_rows=pd.DataFrame(),  # not needed for reporting
            soft_deleted_exclusions=combined_sd_exclusions,
            unexpected_soft_deletes=combined_usd,
        )

        combined_result = ComparisonResult(
            schema_result=schema_result,
            row_classification=combined_row_cls,
            field_mismatches=all_field_mismatches,
            fully_consistent_count=total_consistent,
            pre_normalization_info=pre_norm_info,
        )

        # Run validation checks
        validation = self._run_validation(
            self.config.source_path, self.config.target_path
        )
        combined_result.validation_result = validation

        return self.reporter.build_report(combined_result, self.config)
