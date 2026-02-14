"""Unit tests for the Reporter module."""

import json

import pandas as pd
import pytest

from reconcile.config import ReconciliationConfig
from reconcile.data_comparator import (
    ComparisonResult,
    FieldMismatch,
    RowClassification,
)
from reconcile.reporter import (
    Discrepancy,
    DiscrepancyReport,
    FixRecommendation,
    Reporter,
)
from reconcile.schema_comparator import SchemaResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _empty_df(*cols: str) -> pd.DataFrame:
    return pd.DataFrame(columns=list(cols))


def _make_config(**overrides) -> ReconciliationConfig:
    defaults = dict(
        source_path="source.csv",
        target_path="target.csv",
        join_key="worker_id",
    )
    defaults.update(overrides)
    return ReconciliationConfig(**defaults)


def _make_schema_result(
    matched=None, missing=None, extra=None, naming=None
) -> SchemaResult:
    return SchemaResult(
        matched_columns=matched or [],
        missing_from_target=missing or [],
        extra_in_target=extra or [],
        naming_mismatches=naming or [],
    )


def _make_comparison(
    schema_result=None,
    missing_rows=None,
    orphaned_rows=None,
    matched_rows=None,
    soft_deleted_exclusions=None,
    unexpected_soft_deletes=None,
    field_mismatches=None,
    fully_consistent_count=0,
) -> ComparisonResult:
    key = "worker_id"
    return ComparisonResult(
        schema_result=schema_result or _make_schema_result(),
        row_classification=RowClassification(
            missing_rows=missing_rows if missing_rows is not None else _empty_df(key),
            orphaned_rows=orphaned_rows if orphaned_rows is not None else _empty_df(key),
            matched_rows=matched_rows if matched_rows is not None else _empty_df(key),
            soft_deleted_exclusions=soft_deleted_exclusions if soft_deleted_exclusions is not None else _empty_df(key),
            unexpected_soft_deletes=unexpected_soft_deletes if unexpected_soft_deletes is not None else _empty_df(key),
        ),
        field_mismatches=field_mismatches or [],
        fully_consistent_count=fully_consistent_count,
    )


# ---------------------------------------------------------------------------
# build_report tests
# ---------------------------------------------------------------------------

class TestBuildReport:
    """Tests for Reporter.build_report()."""

    def test_empty_comparison_produces_empty_report(self):
        reporter = Reporter()
        config = _make_config()
        comparison = _make_comparison()
        report = reporter.build_report(comparison, config)

        assert report.source_path == "source.csv"
        assert report.target_path == "target.csv"
        assert report.summary == {}
        assert report.discrepancies == []
        assert report.run_timestamp  # non-empty

    def test_schema_naming_mismatches(self):
        reporter = Reporter()
        config = _make_config()
        schema = _make_schema_result(
            matched=[("WorkerID", "worker_id")],
            naming=[("WorkerID", "worker_id")],
        )
        comparison = _make_comparison(schema_result=schema)
        report = reporter.build_report(comparison, config)

        assert len(report.discrepancies) == 1
        d = report.discrepancies[0]
        assert d.category == "schema_naming_mismatch"
        assert d.severity == "info"
        assert d.root_cause
        assert d.fix_recommendation is not None

    def test_schema_missing_columns(self):
        reporter = Reporter()
        config = _make_config()
        schema = _make_schema_result(missing=["DeletedAt"])
        comparison = _make_comparison(schema_result=schema)
        report = reporter.build_report(comparison, config)

        assert report.summary.get("schema_missing_column") == 1
        d = report.discrepancies[0]
        assert d.category == "schema_missing_column"
        assert d.severity == "critical"
        assert "DeletedAt" in d.description

    def test_schema_extra_columns(self):
        reporter = Reporter()
        config = _make_config()
        schema = _make_schema_result(extra=["extra_col"])
        comparison = _make_comparison(schema_result=schema)
        report = reporter.build_report(comparison, config)

        assert report.summary.get("schema_extra_column") == 1
        d = report.discrepancies[0]
        assert d.category == "schema_extra_column"
        assert d.severity == "warning"

    def test_missing_rows(self):
        reporter = Reporter()
        config = _make_config()
        missing = pd.DataFrame({"worker_id": [1008]})
        comparison = _make_comparison(missing_rows=missing)
        report = reporter.build_report(comparison, config)

        assert report.summary.get("missing_row") == 1
        d = report.discrepancies[0]
        assert d.category == "missing_row"
        assert d.severity == "critical"
        assert "1008" in d.description

    def test_orphaned_rows(self):
        reporter = Reporter()
        config = _make_config()
        orphaned = pd.DataFrame({"worker_id": [1006]})
        comparison = _make_comparison(orphaned_rows=orphaned)
        report = reporter.build_report(comparison, config)

        assert report.summary.get("orphaned_row") == 1
        d = report.discrepancies[0]
        assert d.category == "orphaned_row"
        assert d.severity == "critical"

    def test_soft_deleted_exclusions(self):
        reporter = Reporter()
        config = _make_config()
        soft_del = pd.DataFrame({"worker_id": [1003]})
        comparison = _make_comparison(soft_deleted_exclusions=soft_del)
        report = reporter.build_report(comparison, config)

        assert report.summary.get("soft_deleted_exclusion") == 1
        d = report.discrepancies[0]
        assert d.category == "soft_deleted_exclusion"
        assert d.severity == "info"

    def test_unexpected_soft_deletes(self):
        reporter = Reporter()
        config = _make_config()
        unexpected = pd.DataFrame({"worker_id": [1005]})
        comparison = _make_comparison(unexpected_soft_deletes=unexpected)
        report = reporter.build_report(comparison, config)

        assert report.summary.get("unexpected_soft_delete") == 1
        d = report.discrepancies[0]
        assert d.category == "unexpected_soft_delete"
        assert d.severity == "warning"

    def test_field_mismatches(self):
        reporter = Reporter()
        config = _make_config()
        fm = [FieldMismatch(worker_id=1007, field_name="worker_name",
                            source_value="Alice", target_value="Bob")]
        comparison = _make_comparison(field_mismatches=fm)
        report = reporter.build_report(comparison, config)

        assert report.summary.get("field_mismatch") == 1
        d = report.discrepancies[0]
        assert d.category == "field_mismatch"
        assert d.severity == "warning"
        assert "worker_name" in d.description

    def test_null_handling_field_mismatch(self):
        reporter = Reporter()
        config = _make_config()
        fm = [FieldMismatch(worker_id=1002, field_name="crew_id",
                            source_value=None, target_value=5)]
        comparison = _make_comparison(field_mismatches=fm)
        report = reporter.build_report(comparison, config)

        assert report.summary.get("null_handling") == 1
        d = report.discrepancies[0]
        assert d.category == "null_handling"
        assert d.severity == "info"

    def test_summary_counts_match_discrepancy_list(self):
        reporter = Reporter()
        config = _make_config()
        schema = _make_schema_result(
            missing=["DeletedAt"],
            naming=[("WorkerID", "worker_id")],
            matched=[("WorkerID", "worker_id")],
        )
        missing = pd.DataFrame({"worker_id": [1008]})
        comparison = _make_comparison(schema_result=schema, missing_rows=missing)
        report = reporter.build_report(comparison, config)

        for category, count in report.summary.items():
            actual = sum(1 for d in report.discrepancies if d.category == category)
            assert count == actual, f"Summary count for '{category}' is {count} but found {actual} discrepancies"

    def test_every_discrepancy_has_root_cause(self):
        reporter = Reporter()
        config = _make_config()
        schema = _make_schema_result(
            missing=["DeletedAt"],
            extra=["extra"],
            naming=[("WorkerID", "worker_id")],
            matched=[("WorkerID", "worker_id")],
        )
        missing = pd.DataFrame({"worker_id": [1008]})
        orphaned = pd.DataFrame({"worker_id": [1006]})
        fm = [FieldMismatch(worker_id=1007, field_name="name",
                            source_value="A", target_value="B")]
        comparison = _make_comparison(
            schema_result=schema, missing_rows=missing,
            orphaned_rows=orphaned, field_mismatches=fm,
        )
        report = reporter.build_report(comparison, config)

        for d in report.discrepancies:
            assert d.root_cause, f"Discrepancy '{d.category}' has empty root_cause"

    def test_every_discrepancy_has_fix_recommendation(self):
        reporter = Reporter()
        config = _make_config()
        schema = _make_schema_result(missing=["col_a"], extra=["col_b"])
        missing = pd.DataFrame({"worker_id": [10]})
        comparison = _make_comparison(schema_result=schema, missing_rows=missing)
        report = reporter.build_report(comparison, config)

        for d in report.discrepancies:
            assert d.fix_recommendation is not None
            rec = d.fix_recommendation
            assert rec.authoritative_system
            assert rec.action
            assert len(rec.downstream_impacts) > 0


# ---------------------------------------------------------------------------
# to_json tests
# ---------------------------------------------------------------------------

class TestToJson:
    """Tests for Reporter.to_json()."""

    def test_valid_json_output(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="2024-01-01T00:00:00",
            source_path="src.csv",
            target_path="tgt.csv",
            summary={"missing_row": 1},
            discrepancies=[
                Discrepancy(
                    category="missing_row",
                    severity="critical",
                    description="Row missing",
                    details={"worker_id": 1},
                    root_cause="Row present in source but missing from target",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="source",
                        action="Insert row",
                        downstream_impacts=["Dashboard undercount"],
                    ),
                )
            ],
        )
        result = reporter.to_json(report)
        parsed = json.loads(result)

        assert parsed["run_timestamp"] == "2024-01-01T00:00:00"
        assert parsed["summary"]["missing_row"] == 1
        assert len(parsed["discrepancies"]) == 1
        assert parsed["discrepancies"][0]["category"] == "missing_row"
        assert parsed["discrepancies"][0]["fix_recommendation"]["authoritative_system"] == "source"

    def test_empty_report_json(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="2024-01-01T00:00:00",
            source_path="src.csv",
            target_path="tgt.csv",
        )
        result = reporter.to_json(report)
        parsed = json.loads(result)
        assert parsed["discrepancies"] == []
        assert parsed["summary"] == {}

    def test_json_round_trip_preserves_counts(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="2024-01-01T00:00:00",
            source_path="src.csv",
            target_path="tgt.csv",
            summary={"field_mismatch": 2, "missing_row": 1},
            discrepancies=[
                Discrepancy(category="field_mismatch", severity="warning",
                            description="d1", root_cause="rc1"),
                Discrepancy(category="field_mismatch", severity="warning",
                            description="d2", root_cause="rc2"),
                Discrepancy(category="missing_row", severity="critical",
                            description="d3", root_cause="rc3"),
            ],
        )
        json_str = reporter.to_json(report)
        parsed = json.loads(json_str)

        assert parsed["summary"] == {"field_mismatch": 2, "missing_row": 1}
        assert len(parsed["discrepancies"]) == 3


# ---------------------------------------------------------------------------
# to_markdown tests
# ---------------------------------------------------------------------------

class TestToMarkdown:
    """Tests for Reporter.to_markdown()."""

    def test_markdown_contains_header(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="2024-01-01T00:00:00",
            source_path="src.csv",
            target_path="tgt.csv",
        )
        md = reporter.to_markdown(report)
        assert "# Discrepancy Report" in md
        assert "src.csv" in md
        assert "tgt.csv" in md

    def test_markdown_contains_summary_table(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="2024-01-01T00:00:00",
            source_path="src.csv",
            target_path="tgt.csv",
            summary={"missing_row": 2},
            discrepancies=[
                Discrepancy(category="missing_row", severity="critical",
                            description="Row 1 missing", root_cause="rc"),
                Discrepancy(category="missing_row", severity="critical",
                            description="Row 2 missing", root_cause="rc"),
            ],
        )
        md = reporter.to_markdown(report)
        assert "## Summary" in md
        assert "missing_row" in md
        assert "| 2 |" in md

    def test_markdown_contains_schema_section(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="t",
            source_path="s",
            target_path="t",
            summary={"schema_missing_column": 1},
            discrepancies=[
                Discrepancy(category="schema_missing_column", severity="critical",
                            description="Column 'DeletedAt' missing", root_cause="rc"),
            ],
        )
        md = reporter.to_markdown(report)
        assert "## Schema Differences" in md
        assert "DeletedAt" in md

    def test_markdown_contains_row_section(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="t",
            source_path="s",
            target_path="t",
            summary={"orphaned_row": 1},
            discrepancies=[
                Discrepancy(category="orphaned_row", severity="critical",
                            description="Row 1006 orphaned", root_cause="rc"),
            ],
        )
        md = reporter.to_markdown(report)
        assert "## Row Differences" in md

    def test_markdown_contains_field_section(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="t",
            source_path="s",
            target_path="t",
            summary={"field_mismatch": 1},
            discrepancies=[
                Discrepancy(category="field_mismatch", severity="warning",
                            description="Field diff", root_cause="rc"),
            ],
        )
        md = reporter.to_markdown(report)
        assert "## Field Mismatches" in md

    def test_markdown_contains_fix_recommendations(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="t",
            source_path="s",
            target_path="t",
            summary={"missing_row": 1},
            discrepancies=[
                Discrepancy(
                    category="missing_row", severity="critical",
                    description="Row missing", root_cause="rc",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="source",
                        action="Insert row",
                        downstream_impacts=["Dashboard impact"],
                    ),
                ),
            ],
        )
        md = reporter.to_markdown(report)
        assert "## Fix Recommendations" in md
        assert "source" in md
        assert "Insert row" in md

    def test_empty_report_markdown(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="t", source_path="s", target_path="t",
        )
        md = reporter.to_markdown(report)
        assert "No discrepancies found." in md


# ---------------------------------------------------------------------------
# generate_fix_recommendations tests
# ---------------------------------------------------------------------------

class TestGenerateFixRecommendations:
    """Tests for Reporter.generate_fix_recommendations()."""

    def test_generates_markdown_with_recommendations(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="2024-01-01T00:00:00",
            source_path="s",
            target_path="t",
            summary={"missing_row": 1},
            discrepancies=[
                Discrepancy(
                    category="missing_row", severity="critical",
                    description="Row 1008 missing", root_cause="Missing from target",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="source",
                        action="Insert row 1008",
                        downstream_impacts=["Dashboard undercount"],
                    ),
                ),
            ],
        )
        md = reporter.generate_fix_recommendations(report)
        assert "# Fix Recommendations" in md
        assert "missing_row" in md
        assert "Insert row 1008" in md
        assert "Dashboard undercount" in md
        assert "source" in md

    def test_no_recommendations_message(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="t", source_path="s", target_path="t",
        )
        md = reporter.generate_fix_recommendations(report)
        assert "No fix recommendations" in md

    def test_multiple_recommendations(self):
        reporter = Reporter()
        report = DiscrepancyReport(
            run_timestamp="t",
            source_path="s",
            target_path="t",
            summary={"missing_row": 1, "field_mismatch": 1},
            discrepancies=[
                Discrepancy(
                    category="missing_row", severity="critical",
                    description="Row missing", root_cause="rc",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="source", action="Insert",
                        downstream_impacts=["Impact A"],
                    ),
                ),
                Discrepancy(
                    category="field_mismatch", severity="warning",
                    description="Field diff", root_cause="rc",
                    fix_recommendation=FixRecommendation(
                        authoritative_system="source", action="Update",
                        downstream_impacts=["Impact B"],
                    ),
                ),
            ],
        )
        md = reporter.generate_fix_recommendations(report)
        assert "## 1." in md
        assert "## 2." in md
