"""Integration test: full pipeline against sample data verifying all 8 known discrepancies."""

import pytest

from reconcile.config import ReconciliationConfig, NormalizationRule
from reconcile.engine import ReconciliationEngine


def _make_config():
    """Build a ReconciliationConfig for the sample data."""
    return ReconciliationConfig(
        source_path="data/dbo_workers.csv",
        target_path="data/gold_workers.csv",
        join_key="worker_id",
        normalization_rules=[
            NormalizationRule(name="rename_columns"),
            NormalizationRule(name="lowercase_uuids", params={"uuid_columns": ["project_id"]}),
            NormalizationRule(name="coalesce_nulls"),
        ],
        soft_delete_column="DeletedAt",
    )


@pytest.fixture
def report():
    """Run the full reconciliation pipeline and return the report."""
    config = _make_config()
    engine = ReconciliationEngine(config)
    return engine.run()


class TestIntegrationAllDiscrepancies:
    """Verify all 8 known discrepancies are detected by the full pipeline.

    Requirements: 1.1, 1.2, 2.2, 3.1, 3.2, 4.1, 5.1
    """

    def test_total_discrepancy_count(self, report):
        """The report should contain exactly 10 discrepancies (8 original + 2 new validation)."""
        assert len(report.discrepancies) == 10

    def test_schema_naming_mismatch(self, report):
        """PascalCase vs snake_case consolidated as 1 discrepancy."""
        matches = [d for d in report.discrepancies if d.category == "schema_naming_mismatch"]
        assert len(matches) == 1
        assert "PascalCase" in matches[0].description
        assert "snake_case" in matches[0].description

    def test_schema_missing_column_deleted_at(self, report):
        """deleted_at exists in source but not in target."""
        matches = [
            d for d in report.discrepancies
            if d.category == "schema_missing_column" and d.details.get("column") == "deleted_at"
        ]
        assert len(matches) == 1

    def test_uuid_casing(self, report):
        """project_id UUID casing difference (UPPERCASE vs lowercase)."""
        matches = [
            d for d in report.discrepancies
            if d.category == "uuid_casing" and d.details.get("column") == "project_id"
        ]
        assert len(matches) == 1

    def test_soft_deleted_exclusion_1003(self, report):
        """worker_id=1003 is soft-deleted in source, correctly absent from target."""
        matches = [
            d for d in report.discrepancies
            if d.category == "soft_deleted_exclusion" and d.details.get("worker_id") == 1003
        ]
        assert len(matches) == 1

    def test_orphaned_row_1006(self, report):
        """worker_id=1006 exists in target but not in source."""
        matches = [
            d for d in report.discrepancies
            if d.category == "orphaned_row" and d.details.get("worker_id") == 1006
        ]
        assert len(matches) == 1

    def test_missing_row_1008(self, report):
        """worker_id=1008 exists in source but not in target."""
        matches = [
            d for d in report.discrepancies
            if d.category == "missing_row" and d.details.get("worker_id") == 1008
        ]
        assert len(matches) == 1

    def test_field_mismatch_worker_1007_name(self, report):
        """worker_id=1007 has name mismatch: 'Fatima Al-Rashid' vs 'Fatima Rashid'."""
        matches = [
            d for d in report.discrepancies
            if d.category == "field_mismatch"
            and d.details.get("worker_id") == 1007
            and d.details.get("field_name") == "worker_name"
        ]
        assert len(matches) == 1

    def test_null_handling(self, report):
        """NULL handling difference (crew_id 'NULL' string vs empty/NaN)."""
        matches = [d for d in report.discrepancies if d.category == "null_handling"]
        assert len(matches) == 1

    def test_summary_counts_match_discrepancies(self, report):
        """Summary counts should match the actual discrepancy list."""
        assert sum(report.summary.values()) == len(report.discrepancies)

    def test_all_categories_present(self, report):
        """All 10 expected categories should be present in the report."""
        categories = {d.category for d in report.discrepancies}
        expected = {
            "schema_naming_mismatch",
            "schema_missing_column",
            "uuid_casing",
            "soft_deleted_exclusion",
            "orphaned_row",
            "missing_row",
            "field_mismatch",
            "null_handling",
            "invalid_uuid",
            "intra_null_inconsistency",
        }
        assert categories == expected

    def test_invalid_uuid_in_target(self, report):
        """Target row 1006 has invalid UUID with non-hex characters (mnop)."""
        matches = [
            d for d in report.discrepancies
            if d.category == "invalid_uuid" and d.details.get("worker_id") == 1006
        ]
        assert len(matches) == 1
        assert "non_hex_characters" in matches[0].details.get("reason", "")

    def test_intra_null_inconsistency_crew_id(self, report):
        """Source crew_id has both 'NULL' string and empty string representations."""
        matches = [
            d for d in report.discrepancies
            if d.category == "intra_null_inconsistency"
            and d.details.get("dataset") == "source"
        ]
        assert len(matches) == 1

    def test_soft_delete_recommendation_has_options(self, report):
        """Soft-deleted exclusion recommendation should contain flag/exclude/archive."""
        matches = [d for d in report.discrepancies if d.category == "soft_deleted_exclusion"]
        assert len(matches) == 1
        action = matches[0].fix_recommendation.action.lower()
        assert "flag" in action
        assert "exclude" in action
        assert "archive" in action
