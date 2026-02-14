"""Tests for the ReconciliationEngine orchestrator."""

import pytest
import pandas as pd

from reconcile.config import ReconciliationConfig, NormalizationRule
from reconcile.engine import ReconciliationEngine
from reconcile.reporter import DiscrepancyReport


def _make_config(source_path="data/dbo_workers.csv", target_path="data/gold_workers.csv"):
    """Build a ReconciliationConfig matching the sample data."""
    return ReconciliationConfig(
        source_path=source_path,
        target_path=target_path,
        join_key="worker_id",
        column_mapping={
            "WorkerID": "worker_id",
            "ProjectID": "project_id",
            "WorkerCode": "worker_code",
            "WorkerName": "worker_name",
            "TradeID": "trade_id",
            "CrewID": "crew_id",
            "Status": "status",
            "HireDate": "hire_date",
            "CreatedAt": "created_at",
            "DeletedAt": None,
        },
        normalization_rules=[
            NormalizationRule(name="rename_columns"),
            NormalizationRule(
                name="lowercase_uuids",
                params={"uuid_columns": ["project_id"]},
            ),
            NormalizationRule(name="coalesce_nulls"),
        ],
        soft_delete_column="DeletedAt",
        chunk_size=3,
    )


class TestReconciliationEngineRun:
    """Tests for the full in-memory run() method."""

    def test_run_returns_discrepancy_report(self):
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run()
        assert isinstance(report, DiscrepancyReport)

    def test_run_detects_schema_missing_column(self):
        """deleted_at exists in source but not target after normalization."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run()
        schema_missing = [
            d for d in report.discrepancies if d.category == "schema_missing_column"
        ]
        missing_cols = [d.details["column"] for d in schema_missing]
        assert "deleted_at" in missing_cols

    def test_run_detects_orphaned_row(self):
        """Worker 1006 is in target but not source."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run()
        orphaned = [
            d for d in report.discrepancies if d.category == "orphaned_row"
        ]
        orphan_ids = [d.details["worker_id"] for d in orphaned]
        assert 1006 in orphan_ids

    def test_run_detects_missing_row(self):
        """Worker 1008 is in source but not target."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run()
        missing = [
            d for d in report.discrepancies if d.category == "missing_row"
        ]
        missing_ids = [d.details["worker_id"] for d in missing]
        assert 1008 in missing_ids

    def test_run_detects_soft_deleted_exclusion(self):
        """Worker 1003 is soft-deleted in source and absent from target."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run()
        sd = [
            d for d in report.discrepancies
            if d.category == "soft_deleted_exclusion"
        ]
        sd_ids = [d.details["worker_id"] for d in sd]
        assert 1003 in sd_ids

    def test_run_detects_field_mismatch_worker_name(self):
        """Worker 1007: 'Fatima Al-Rashid' vs 'Fatima Rashid'."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run()
        name_mismatches = [
            d for d in report.discrepancies
            if d.category == "field_mismatch"
            and d.details.get("field_name") == "worker_name"
            and d.details.get("worker_id") == 1007
        ]
        assert len(name_mismatches) == 1

    def test_run_summary_has_counts(self):
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run()
        assert isinstance(report.summary, dict)
        assert sum(report.summary.values()) == len(report.discrepancies)


class TestReconciliationEngineRunChunked:
    """Tests for the chunk-based run_chunked() method."""

    def test_run_chunked_returns_discrepancy_report(self):
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run_chunked()
        assert isinstance(report, DiscrepancyReport)

    def test_run_chunked_detects_orphaned_row(self):
        """Worker 1006 should be detected as orphaned even with chunking."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run_chunked()
        orphaned = [
            d for d in report.discrepancies if d.category == "orphaned_row"
        ]
        orphan_ids = [d.details["worker_id"] for d in orphaned]
        assert 1006 in orphan_ids

    def test_run_chunked_detects_missing_row(self):
        """Worker 1008 should be detected as missing even with chunking."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run_chunked()
        missing = [
            d for d in report.discrepancies if d.category == "missing_row"
        ]
        missing_ids = [d.details["worker_id"] for d in missing]
        assert 1008 in missing_ids

    def test_run_chunked_detects_soft_deleted_exclusion(self):
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run_chunked()
        sd = [
            d for d in report.discrepancies
            if d.category == "soft_deleted_exclusion"
        ]
        sd_ids = [d.details["worker_id"] for d in sd]
        assert 1003 in sd_ids

    def test_run_chunked_detects_field_mismatch(self):
        config = _make_config()
        engine = ReconciliationEngine(config)
        report = engine.run_chunked()
        name_mismatches = [
            d for d in report.discrepancies
            if d.category == "field_mismatch"
            and d.details.get("field_name") == "worker_name"
            and d.details.get("worker_id") == 1007
        ]
        assert len(name_mismatches) == 1

    def test_chunked_and_full_produce_same_categories(self):
        """Chunked and full runs should find the same discrepancy categories."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        full_report = engine.run()
        chunked_report = engine.run_chunked()

        full_cats = sorted(full_report.summary.keys())
        chunked_cats = sorted(chunked_report.summary.keys())
        assert full_cats == chunked_cats

    def test_chunked_and_full_produce_same_summary_counts(self):
        """Chunked and full runs should produce the same summary counts."""
        config = _make_config()
        engine = ReconciliationEngine(config)
        full_report = engine.run()
        chunked_report = engine.run_chunked()

        assert full_report.summary == chunked_report.summary


class TestEngineNormalizesSoftDeleteColumn:
    """Verify the engine normalizes the soft_delete_column name."""

    def test_soft_delete_column_is_normalized(self):
        config = _make_config()
        engine = ReconciliationEngine(config)
        assert engine._normalized_soft_delete_column == "deleted_at"
        assert engine.data_comparator.soft_delete_column == "deleted_at"

    def test_no_soft_delete_column(self):
        config = _make_config()
        config.soft_delete_column = None
        # Re-init to bypass __post_init__ validation (soft_delete_column is optional)
        engine = ReconciliationEngine(config)
        assert engine._normalized_soft_delete_column is None
        assert engine.data_comparator.soft_delete_column is None
