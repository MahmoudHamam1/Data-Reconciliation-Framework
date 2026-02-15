"""Reporter for generating discrepancy reports and fix recommendations."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime

import pandas as pd

from reconcile.config import ReconciliationConfig
from reconcile.data_comparator import ComparisonResult, PreNormalizationInfo, ValidationResult


@dataclass
class FixRecommendation:
    """A recommended fix for a discrepancy."""

    authoritative_system: str  # "source" or "target"
    action: str  # description of the fix
    downstream_impacts: list[str] = field(default_factory=list)


@dataclass
class Discrepancy:
    """A single discrepancy found during reconciliation."""

    category: str  # e.g., "schema_missing_column", "missing_row", "field_mismatch"
    severity: str  # "critical", "warning", "info"
    description: str
    details: dict = field(default_factory=dict)
    root_cause: str = ""
    fix_recommendation: FixRecommendation | None = None


@dataclass
class DiscrepancyReport:
    """Structured report of all discrepancies from a reconciliation run."""

    run_timestamp: str
    source_path: str
    target_path: str
    summary: dict[str, int] = field(default_factory=dict)
    discrepancies: list[Discrepancy] = field(default_factory=list)


class Reporter:
    """Generates structured discrepancy reports and fix recommendations."""

    def build_report(
        self, comparison: ComparisonResult, config: ReconciliationConfig
    ) -> DiscrepancyReport:
        """Build structured discrepancy report from comparison results.

        Converts a ComparisonResult into a DiscrepancyReport with root cause
        annotations and fix recommendations for every discrepancy.
        """
        discrepancies: list[Discrepancy] = []

        # --- Schema discrepancies ---
        schema = comparison.schema_result

        for src_name, tgt_name in schema.naming_mismatches:
            discrepancies.append(Discrepancy(
                category="schema_naming_mismatch",
                severity="info",
                description=f"Column naming convention differs: '{src_name}' vs '{tgt_name}'",
                details={"source_name": src_name, "target_name": tgt_name},
                root_cause="PascalCase vs snake_case naming convention",
                fix_recommendation=FixRecommendation(
                    authoritative_system="target",
                    action=f"Map source column '{src_name}' to target column '{tgt_name}' in the ETL pipeline",
                    downstream_impacts=["Column references in reporting queries must use the mapped name"],
                ),
            ))

        for col in schema.missing_from_target:
            # Check if this is the configured soft-delete column
            is_soft_delete_col = (
                config.soft_delete_column is not None
                and col.lower().replace("_", "") == config.soft_delete_column.lower().replace("_", "")
            )
            if is_soft_delete_col:
                discrepancies.append(Discrepancy(
                    category="schema_missing_column",
                    severity="critical",
                    description=f"Column '{col}' exists in source but not in target",
                    details={"column": col, "is_soft_delete_column": True},
                    root_cause="Column exists in source but not in target",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="source",
                        action=(
                            f"Column '{col}' is the soft-delete indicator — exclusion from the target mapping is expected. "
                            f"Recommend adding a boolean 'is_deleted' flag in the target, or archiving soft-deleted records "
                            f"to a separate table, rather than replicating the raw timestamp column"
                        ),
                        downstream_impacts=[
                            "Soft-deleted records may need a flag or archive mechanism in the target for auditability",
                            "Downstream reports should filter on the flag to exclude logically deleted records",
                        ],
                    ),
                ))
            else:
                discrepancies.append(Discrepancy(
                    category="schema_missing_column",
                    severity="critical",
                    description=f"Column '{col}' exists in source but not in target",
                    details={"column": col},
                    root_cause="Column exists in source but not in target",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="source",
                        action=f"Add column '{col}' to the target schema or explicitly exclude it in the mapping",
                        downstream_impacts=[
                            "Downstream reports depending on this column will have missing data",
                            "Calculated columns referencing this field may break",
                        ],
                    ),
                ))

        for col in schema.extra_in_target:
            discrepancies.append(Discrepancy(
                category="schema_extra_column",
                severity="warning",
                description=f"Column '{col}' exists in target but not in source",
                details={"column": col},
                root_cause="Column exists in target but not in source",
                fix_recommendation=FixRecommendation(
                    authoritative_system="target",
                    action=f"Verify column '{col}' is intentionally added in target or remove it",
                    downstream_impacts=["Dashboards referencing this column may show stale or incorrect data"],
                ),
            ))

        # --- Pre-normalization discrepancies ---
        pre_norm = comparison.pre_normalization_info
        if pre_norm is not None:
            # Schema naming convention differences — report as a single consolidated discrepancy
            if pre_norm.naming_convention_diffs:
                column_pairs = [f"'{src}' → '{tgt}'" for src, tgt in pre_norm.naming_convention_diffs]
                discrepancies.append(Discrepancy(
                    category="schema_naming_mismatch",
                    severity="info",
                    description=(
                        f"Schema naming convention differs: source uses PascalCase, target uses snake_case "
                        f"({len(pre_norm.naming_convention_diffs)} columns affected: "
                        f"{', '.join(column_pairs)})"
                    ),
                    details={
                        "convention_source": "PascalCase",
                        "convention_target": "snake_case",
                        "column_mappings": [
                            {"source": src, "target": tgt}
                            for src, tgt in pre_norm.naming_convention_diffs
                        ],
                    },
                    root_cause="PascalCase vs snake_case naming convention difference between source and target systems",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="target",
                        action="Apply snake_case column mapping in the ETL pipeline for all source columns",
                        downstream_impacts=["Column references in reporting queries must use the mapped names"],
                    ),
                ))

            # UUID casing differences
            for col in pre_norm.uuid_casing_columns:
                discrepancies.append(Discrepancy(
                    category="uuid_casing",
                    severity="info",
                    description=f"UUID casing differs for column '{col}': source uses UPPERCASE, target uses lowercase",
                    details={"column": col},
                    root_cause="UUID casing convention differs between source (UPPERCASE) and target (lowercase)",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="target",
                        action=f"Normalize UUID casing for column '{col}' to lowercase in the ETL pipeline",
                        downstream_impacts=[
                            "JOIN operations on UUID columns may fail if casing is not normalized",
                            "String comparisons on UUIDs will produce false mismatches without normalization",
                        ],
                    ),
                ))

            # NULL handling differences
            for nh in pre_norm.null_handling_fields:
                discrepancies.append(Discrepancy(
                    category="null_handling",
                    severity="info",
                    description=(
                        f"NULL handling differs for field '{nh['field']}' on {config.join_key}={nh['worker_id']}: "
                        f"source='{nh['source_value']}' vs target is empty/NULL"
                    ),
                    details={
                        "worker_id": nh["worker_id"],
                        "field_name": nh["field"],
                        "source_value": str(nh["source_value"]),
                        "target_value": _serialize_value(nh["target_value"]),
                    },
                    root_cause="NULL representation differs between systems (string 'NULL' vs empty/NaN)",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="target",
                        action=f"Standardize NULL representation for field '{nh['field']}' in the ETL pipeline to use consistent NULL handling",
                        downstream_impacts=[
                            "Queries filtering on NULL values may return different results across systems",
                            "Aggregation functions (COUNT, SUM) may handle NULLs differently",
                        ],
                    ),
                ))

        # --- Row-level discrepancies ---
        row_cls = comparison.row_classification
        src_name = config.source_system_name
        tgt_name = config.target_system_name
        is_bidi = config.sync_direction == "bidirectional"

        for _, row in row_cls.missing_rows.iterrows():
            worker_id = row.get(config.join_key, "unknown")
            if is_bidi:
                failed_direction = f"{src_name}→{tgt_name}"
                root = f"Row present in {src_name} but missing from {tgt_name} (failed {failed_direction} sync)"
                action = f"Sync row {config.join_key}={worker_id} from {src_name} to {tgt_name}"
            else:
                failed_direction = None
                root = "Row present in source but missing from target"
                action = f"Insert row {config.join_key}={worker_id} into the target system"
            details = {"worker_id": worker_id}
            if failed_direction:
                details["sync_direction"] = failed_direction
            discrepancies.append(Discrepancy(
                category="missing_row",
                severity="critical",
                description=f"Row with {config.join_key}={worker_id} present in {src_name} but missing from {tgt_name}",
                details=details,
                root_cause=root,
                fix_recommendation=FixRecommendation(
                    authoritative_system=src_name,
                    action=action,
                    downstream_impacts=[
                        f"Dashboards sourced from {tgt_name} will undercount records",
                        "Aggregations and KPIs may be inaccurate",
                    ],
                ),
            ))

        for _, row in row_cls.orphaned_rows.iterrows():
            worker_id = row.get(config.join_key, "unknown")
            if is_bidi:
                failed_direction = f"{tgt_name}→{src_name}"
                root = f"Row present in {tgt_name} but missing from {src_name} (failed {failed_direction} sync)"
                action = f"Sync row {config.join_key}={worker_id} from {tgt_name} to {src_name}, or remove from {tgt_name} if it should not exist"
            else:
                failed_direction = None
                root = "Row present in target but not in source"
                action = f"Remove row {config.join_key}={worker_id} from the target system or investigate its origin"
            details = {"worker_id": worker_id}
            if failed_direction:
                details["sync_direction"] = failed_direction
            discrepancies.append(Discrepancy(
                category="orphaned_row",
                severity="critical",
                description=f"Row with {config.join_key}={worker_id} present in {tgt_name} but not in {src_name}",
                details=details,
                root_cause=root,
                fix_recommendation=FixRecommendation(
                    authoritative_system=tgt_name,
                    action=action,
                    downstream_impacts=[
                        f"Dashboards sourced from {tgt_name} may show phantom records",
                        "Join operations with related tables may produce unexpected results",
                    ],
                ),
            ))

        for _, row in row_cls.soft_deleted_exclusions.iterrows():
            worker_id = row.get(config.join_key, "unknown")
            discrepancies.append(Discrepancy(
                category="soft_deleted_exclusion",
                severity="info",
                description=f"Row with {config.join_key}={worker_id} is soft-deleted in source and correctly excluded from target",
                details={"worker_id": worker_id},
                root_cause="Soft-deleted in source, correctly excluded from target",
                fix_recommendation=FixRecommendation(
                    authoritative_system="source",
                    action=(
                        f"Row {config.join_key}={worker_id} is soft-deleted in source. "
                        f"Options: (1) Flag the record as deleted in the target with an 'is_deleted' column, "
                        f"(2) Explicitly exclude the record from target pipelines, "
                        f"(3) Archive the record to a separate historical table"
                    ),
                    downstream_impacts=[
                        "Flagging preserves audit trail while filtering from active queries",
                        "Exclusion keeps the target clean but loses historical context",
                        "Archiving provides full history without cluttering the active dataset",
                    ],
                ),
            ))

        for _, row in row_cls.unexpected_soft_deletes.iterrows():
            worker_id = row.get(config.join_key, "unknown")
            discrepancies.append(Discrepancy(
                category="unexpected_soft_delete",
                severity="warning",
                description=f"Row with {config.join_key}={worker_id} is soft-deleted in source but still present in target",
                details={"worker_id": worker_id},
                root_cause="Soft-deleted in source but still present in target",
                fix_recommendation=FixRecommendation(
                    authoritative_system="source",
                    action=f"Remove row {config.join_key}={worker_id} from target or update the ETL to filter soft deletes",
                    downstream_impacts=[
                        "Dashboards may include logically deleted records",
                        "Record counts will be inflated",
                    ],
                ),
            ))

        # --- Field-level discrepancies ---
        for fm in comparison.field_mismatches:
            # Detect null-handling discrepancies
            src_is_null = pd.isna(fm.source_value) if not isinstance(fm.source_value, str) else False
            tgt_is_null = pd.isna(fm.target_value) if not isinstance(fm.target_value, str) else False
            is_null_handling = src_is_null or tgt_is_null

            if is_null_handling:
                category = "null_handling"
                severity = "info"
                root_cause = "NULL representation differs between systems"
            else:
                category = "field_mismatch"
                severity = "warning"
                root_cause = "Field value differs between source and target"

            discrepancies.append(Discrepancy(
                category=category,
                severity=severity,
                description=(
                    f"Field '{fm.field_name}' differs for {config.join_key}={fm.worker_id}: "
                    f"source='{fm.source_value}' vs target='{fm.target_value}'"
                ),
                details={
                    "worker_id": fm.worker_id,
                    "field_name": fm.field_name,
                    "source_value": _serialize_value(fm.source_value),
                    "target_value": _serialize_value(fm.target_value),
                },
                root_cause=root_cause,
                fix_recommendation=FixRecommendation(
                    authoritative_system="source",
                    action=(
                        f"Update field '{fm.field_name}' for {config.join_key}={fm.worker_id} "
                        f"in target to match source value '{fm.source_value}'"
                    ),
                    downstream_impacts=[
                        f"Reports filtering or grouping by '{fm.field_name}' may show different results",
                        "Calculated columns depending on this field may need recalculation",
                    ],
                ),
            ))

        # --- Validation discrepancies ---
        validation = comparison.validation_result
        if validation is not None:
            # Invalid UUIDs
            for f in validation.uuid_failures:
                discrepancies.append(Discrepancy(
                    category="invalid_uuid",
                    severity="critical",
                    description=(
                        f"Invalid UUID in column '{f.column}' for {config.join_key}={f.row_id}: "
                        f"'{f.value}' ({f.reason})"
                    ),
                    details={
                        "worker_id": f.row_id,
                        "column": f.column,
                        "value": f.value,
                        "reason": f.reason,
                    },
                    root_cause=f"UUID value contains {f.reason.replace('_', ' ')}",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="source",
                        action=f"Fix invalid UUID '{f.value}' in column '{f.column}' for {config.join_key}={f.row_id}",
                        downstream_impacts=[
                            "JOIN operations on this UUID column will fail or produce incorrect matches",
                            "Data integrity constraints may be violated",
                        ],
                    ),
                ))

            # Intra-NULL inconsistencies
            for inc in validation.intra_null_inconsistencies:
                dataset = inc.get("dataset", "unknown")
                field_name = inc.get("field", "unknown")
                reprs = inc.get("representations", {})
                repr_desc = ", ".join(
                    f"'{k}' ({len(v)} rows)" for k, v in reprs.items()
                )
                discrepancies.append(Discrepancy(
                    category="intra_null_inconsistency",
                    severity="warning",
                    description=(
                        f"Inconsistent NULL representations in {dataset} field '{field_name}': {repr_desc}"
                    ),
                    details={
                        "dataset": dataset,
                        "field": field_name,
                        "representations": {k: v for k, v in reprs.items()},
                    },
                    root_cause=f"Multiple NULL representations coexist in the same column within the {dataset} dataset",
                    fix_recommendation=FixRecommendation(
                        authoritative_system=dataset,
                        action=f"Standardize NULL representation in {dataset} field '{field_name}' to use a single convention (empty string or database NULL)",
                        downstream_impacts=[
                            "Inconsistent NULLs cause unreliable filtering and aggregation",
                            "ETL pipelines may handle different representations differently",
                        ],
                    ),
                ))

            # Pattern violations
            for pv in validation.pattern_violations:
                dataset = pv.get("dataset", "unknown")
                discrepancies.append(Discrepancy(
                    category="pattern_violation",
                    severity="warning",
                    description=(
                        f"Pattern violation in {dataset} column '{pv['column']}' for "
                        f"{config.join_key}={pv['row_id']}: '{pv['value']}' does not match "
                        f"expected pattern '{pv['expected_pattern']}'"
                    ),
                    details={
                        "dataset": dataset,
                        "worker_id": pv["row_id"],
                        "column": pv["column"],
                        "value": pv["value"],
                        "expected_pattern": pv["expected_pattern"],
                    },
                    root_cause=f"Field value does not conform to expected data type or pattern",
                    fix_recommendation=FixRecommendation(
                        authoritative_system=dataset,
                        action=f"Fix value '{pv['value']}' in {dataset} column '{pv['column']}' to match pattern '{pv['expected_pattern']}'",
                        downstream_impacts=[
                            "Inconsistent data types may cause query failures or incorrect results",
                            "Downstream transformations expecting the pattern may break",
                        ],
                    ),
                ))

        # --- Build summary ---
        summary: dict[str, int] = {}
        for d in discrepancies:
            summary[d.category] = summary.get(d.category, 0) + 1

        return DiscrepancyReport(
            run_timestamp=datetime.now().isoformat(),
            source_path=config.source_path,
            target_path=config.target_path,
            summary=summary,
            discrepancies=discrepancies,
        )

    def to_json(self, report: DiscrepancyReport) -> str:
        """Serialize the DiscrepancyReport to JSON."""
        data = {
            "run_timestamp": report.run_timestamp,
            "source_path": report.source_path,
            "target_path": report.target_path,
            "summary": report.summary,
            "discrepancies": [_discrepancy_to_dict(d) for d in report.discrepancies],
        }
        return json.dumps(data, indent=2, default=str)

    def to_markdown(self, report: DiscrepancyReport) -> str:
        """Render the DiscrepancyReport as Markdown."""
        lines: list[str] = []
        lines.append("# Discrepancy Report")
        lines.append("")
        lines.append(f"**Run timestamp:** {report.run_timestamp}")
        lines.append(f"**Source:** {report.source_path}")
        lines.append(f"**Target:** {report.target_path}")
        lines.append("")

        # Summary section
        lines.append("## Summary")
        lines.append("")
        if report.summary:
            lines.append("| Category | Count |")
            lines.append("|----------|-------|")
            for category, count in sorted(report.summary.items()):
                lines.append(f"| {category} | {count} |")
        else:
            lines.append("No discrepancies found.")
        lines.append("")

        # Group discrepancies by type
        schema_discs = [d for d in report.discrepancies if d.category.startswith("schema_")]
        normalization_discs = [d for d in report.discrepancies if d.category in ("uuid_casing", "null_handling")]
        row_discs = [d for d in report.discrepancies if d.category in (
            "missing_row", "orphaned_row", "soft_deleted_exclusion", "unexpected_soft_delete"
        )]
        field_discs = [d for d in report.discrepancies if d.category == "field_mismatch"]

        if schema_discs:
            lines.append("## Schema Differences")
            lines.append("")
            for d in schema_discs:
                lines.append(f"- **[{d.severity.upper()}]** {d.description}")
                lines.append(f"  - Root cause: {d.root_cause}")
            lines.append("")

        if normalization_discs:
            lines.append("## Normalization Differences")
            lines.append("")
            for d in normalization_discs:
                lines.append(f"- **[{d.severity.upper()}]** {d.description}")
                lines.append(f"  - Root cause: {d.root_cause}")
            lines.append("")

        if row_discs:
            lines.append("## Row Differences")
            lines.append("")
            for d in row_discs:
                lines.append(f"- **[{d.severity.upper()}]** {d.description}")
                lines.append(f"  - Root cause: {d.root_cause}")
            lines.append("")

        if field_discs:
            lines.append("## Field Mismatches")
            lines.append("")
            for d in field_discs:
                lines.append(f"- **[{d.severity.upper()}]** {d.description}")
                lines.append(f"  - Root cause: {d.root_cause}")
            lines.append("")

        # Fix recommendations section
        recs = [d for d in report.discrepancies if d.fix_recommendation is not None]
        if recs:
            lines.append("## Fix Recommendations")
            lines.append("")
            for i, d in enumerate(recs, 1):
                rec = d.fix_recommendation
                lines.append(f"{i}. **{d.description}**")
                lines.append(f"   - Authoritative system: {rec.authoritative_system}")
                lines.append(f"   - Action: {rec.action}")
                lines.append(f"   - Downstream impacts: {', '.join(rec.downstream_impacts)}")
            lines.append("")

        return "\n".join(lines)

    def generate_fix_recommendations(self, report: DiscrepancyReport) -> str:
        """Generate a Markdown document listing fix recommendations."""
        lines: list[str] = []
        lines.append("# Fix Recommendations")
        lines.append("")
        lines.append(f"Generated from reconciliation run at {report.run_timestamp}")
        lines.append("")

        recs = [d for d in report.discrepancies if d.fix_recommendation is not None]

        if not recs:
            lines.append("No fix recommendations — all data is consistent.")
            lines.append("")
            return "\n".join(lines)

        for i, d in enumerate(recs, 1):
            rec = d.fix_recommendation
            lines.append(f"## {i}. {d.category} — {d.severity.upper()}")
            lines.append("")
            lines.append(f"**Discrepancy:** {d.description}")
            lines.append("")
            lines.append(f"**Root cause:** {d.root_cause}")
            lines.append("")
            lines.append(f"**Authoritative system:** {rec.authoritative_system}")
            lines.append("")
            lines.append(f"**Action:** {rec.action}")
            lines.append("")
            lines.append("**Downstream impacts:**")
            lines.append("")
            for impact in rec.downstream_impacts:
                lines.append(f"- {impact}")
            lines.append("")

        return "\n".join(lines)


def _serialize_value(val) -> str:
    """Convert a value to a JSON-safe string representation."""
    if pd.isna(val):
        return None
    return val


def _discrepancy_to_dict(d: Discrepancy) -> dict:
    """Convert a Discrepancy to a plain dict for JSON serialization."""
    result = {
        "category": d.category,
        "severity": d.severity,
        "description": d.description,
        "details": d.details,
        "root_cause": d.root_cause,
    }
    if d.fix_recommendation is not None:
        result["fix_recommendation"] = {
            "authoritative_system": d.fix_recommendation.authoritative_system,
            "action": d.fix_recommendation.action,
            "downstream_impacts": d.fix_recommendation.downstream_impacts,
        }
    else:
        result["fix_recommendation"] = None
    return result
