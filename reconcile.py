#!/usr/bin/env python3
"""CLI entry point for the Data Reconciliation Framework.

Usage:
    python reconcile.py --source data/dbo_workers.csv --target data/gold_workers.csv --join-key worker_id
"""

from __future__ import annotations

import argparse
import os
import sys

from reconcile.config import ReconciliationConfig, NormalizationRule
from reconcile.engine import ReconciliationEngine
from reconcile.reporter import Reporter


def build_parser() -> argparse.ArgumentParser:
    """Build and return the argument parser."""
    parser = argparse.ArgumentParser(
        description="Data Reconciliation Framework — compare source and target datasets",
    )
    parser.add_argument(
        "--source", required=True, help="Path to the source CSV file"
    )
    parser.add_argument(
        "--target", required=True, help="Path to the target CSV file"
    )
    parser.add_argument(
        "--join-key", required=True, help="Column name used as the join key"
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=10_000,
        help="Number of rows per chunk (default: 10000)",
    )
    parser.add_argument(
        "--output-format",
        choices=["markdown", "json", "both"],
        default="both",
        help="Output format for the discrepancy report (default: both)",
    )
    parser.add_argument(
        "--soft-delete-column",
        default=None,
        help="Column name indicating soft deletes (e.g., DeletedAt)",
    )
    parser.add_argument(
        "--uuid-columns",
        default=None,
        help="Comma-separated list of UUID columns to lowercase",
    )
    parser.add_argument(
        "--output-dir",
        default=".",
        help="Directory for output files (default: current directory)",
    )
    parser.add_argument(
        "--sync-direction",
        choices=["source_to_target", "target_to_source", "bidirectional"],
        default="source_to_target",
        help="Sync direction: source_to_target, target_to_source, or bidirectional (default: source_to_target)",
    )
    parser.add_argument(
        "--source-system-name",
        default="source",
        help="Human-readable name for the source system (default: source)",
    )
    parser.add_argument(
        "--target-system-name",
        default="target",
        help="Human-readable name for the target system (default: target)",
    )
    return parser


def build_normalization_rules(args: argparse.Namespace) -> list[NormalizationRule]:
    """Build the list of normalization rules from CLI arguments."""
    rules: list[NormalizationRule] = [
        NormalizationRule(name="rename_columns", enabled=True),
        NormalizationRule(name="coalesce_nulls", enabled=True),
    ]
    if args.uuid_columns:
        columns = [c.strip() for c in args.uuid_columns.split(",")]
        rules.append(
            NormalizationRule(
                name="lowercase_uuids",
                enabled=True,
                params={"uuid_columns": columns},
            )
        )
    return rules


def main(argv: list[str] | None = None) -> int:
    """Main entry point. Returns 0 on success, 1 on error."""
    parser = build_parser()
    args = parser.parse_args(argv)

    # Build normalization rules
    rules = build_normalization_rules(args)

    # Build config
    config = ReconciliationConfig(
        source_path=args.source,
        target_path=args.target,
        join_key=args.join_key,
        normalization_rules=rules,
        soft_delete_column=args.soft_delete_column,
        chunk_size=args.chunk_size,
        output_format=args.output_format,
        sync_direction=args.sync_direction,
        source_system_name=args.source_system_name,
        target_system_name=args.target_system_name,
    )

    # Create engine and run
    engine = ReconciliationEngine(config)

    # Determine total rows to decide chunked vs full
    try:
        import pandas as pd

        total_rows = sum(1 for _ in open(config.source_path)) - 1  # subtract header
    except Exception:
        total_rows = config.chunk_size + 1  # default to chunked on error

    if config.chunk_size < total_rows:
        report = engine.run_chunked()
    else:
        report = engine.run()

    # Ensure output directory exists
    os.makedirs(args.output_dir, exist_ok=True)

    reporter = Reporter()

    # Write discrepancy report based on output format
    if args.output_format in ("markdown", "both"):
        md_path = os.path.join(args.output_dir, "discrepancy_report.md")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(reporter.to_markdown(report))
        print(f"Wrote {md_path}")

    if args.output_format in ("json", "both"):
        json_path = os.path.join(args.output_dir, "discrepancy_report.json")
        with open(json_path, "w", encoding="utf-8") as f:
            f.write(reporter.to_json(report))
        print(f"Wrote {json_path}")

    # Write fix recommendations
    fixes_path = os.path.join(args.output_dir, "fixes.md")
    with open(fixes_path, "w", encoding="utf-8") as f:
        f.write(reporter.generate_fix_recommendations(report))
    print(f"Wrote {fixes_path}")

    # Print summary to stdout
    print()
    print("=== Reconciliation Summary ===")
    print(f"Source: {config.source_path}")
    print(f"Target: {config.target_path}")
    print(f"Join key: {config.join_key}")
    total = sum(report.summary.values())
    print(f"Total discrepancies: {total}")
    for category, count in sorted(report.summary.items()):
        print(f"  {category}: {count}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
