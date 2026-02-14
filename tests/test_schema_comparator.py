"""Unit tests for the SchemaComparator component."""

from reconcile.schema_comparator import SchemaComparator, SchemaResult


class TestSchemaResult:
    def test_dataclass_fields(self):
        result = SchemaResult(
            matched_columns=[("a", "a")],
            missing_from_target=["b"],
            extra_in_target=["c"],
            naming_mismatches=[("D", "d")],
        )
        assert result.matched_columns == [("a", "a")]
        assert result.missing_from_target == ["b"]
        assert result.extra_in_target == ["c"]
        assert result.naming_mismatches == [("D", "d")]


class TestSchemaComparatorMappedColumns:
    """Tests for columns resolved via column_mapping."""

    def test_full_mapping_all_matched(self):
        source = ["WorkerID", "WorkerName"]
        target = ["worker_id", "worker_name"]
        mapping = {"WorkerID": "worker_id", "WorkerName": "worker_name"}

        result = SchemaComparator().compare(source, target, mapping)

        assert set(result.matched_columns) == {
            ("WorkerID", "worker_id"),
            ("WorkerName", "worker_name"),
        }
        assert result.missing_from_target == []
        assert result.extra_in_target == []

    def test_mapping_to_none_is_missing(self):
        source = ["WorkerID", "DeletedAt"]
        target = ["worker_id"]
        mapping = {"WorkerID": "worker_id", "DeletedAt": None}

        result = SchemaComparator().compare(source, target, mapping)

        assert result.matched_columns == [("WorkerID", "worker_id")]
        assert result.missing_from_target == ["DeletedAt"]

    def test_mapping_to_nonexistent_target_is_missing(self):
        source = ["WorkerID", "Foo"]
        target = ["worker_id"]
        mapping = {"WorkerID": "worker_id", "Foo": "bar"}

        result = SchemaComparator().compare(source, target, mapping)

        assert result.missing_from_target == ["Foo"]

    def test_naming_mismatches_detected(self):
        source = ["WorkerID", "Status"]
        target = ["worker_id", "Status"]
        mapping = {"WorkerID": "worker_id", "Status": "Status"}

        result = SchemaComparator().compare(source, target, mapping)

        assert ("WorkerID", "worker_id") in result.naming_mismatches
        # Same-name mapping is NOT a mismatch
        assert ("Status", "Status") not in result.naming_mismatches


class TestSchemaComparatorUnmappedColumns:
    """Tests for columns without a mapping entry (direct match)."""

    def test_direct_match_in_target(self):
        source = ["status"]
        target = ["status"]
        mapping: dict[str, str] = {}

        result = SchemaComparator().compare(source, target, mapping)

        assert result.matched_columns == [("status", "status")]
        assert result.missing_from_target == []
        assert result.extra_in_target == []

    def test_no_direct_match_is_missing(self):
        source = ["FooBar"]
        target = ["baz"]
        mapping: dict[str, str] = {}

        result = SchemaComparator().compare(source, target, mapping)

        assert result.missing_from_target == ["FooBar"]
        assert result.extra_in_target == ["baz"]


class TestSchemaComparatorExtraColumns:
    """Tests for extra columns in target."""

    def test_extra_columns_detected(self):
        source = ["WorkerID"]
        target = ["worker_id", "extra_col"]
        mapping = {"WorkerID": "worker_id"}

        result = SchemaComparator().compare(source, target, mapping)

        assert result.extra_in_target == ["extra_col"]

    def test_multiple_extra_columns(self):
        source: list[str] = []
        target = ["a", "b", "c"]
        mapping: dict[str, str] = {}

        result = SchemaComparator().compare(source, target, mapping)

        assert result.extra_in_target == ["a", "b", "c"]


class TestSchemaComparatorEdgeCases:
    """Edge cases and realistic scenarios."""

    def test_empty_inputs(self):
        result = SchemaComparator().compare([], [], {})
        assert result == SchemaResult([], [], [], [])

    def test_identical_columns_no_mapping(self):
        cols = ["a", "b", "c"]
        result = SchemaComparator().compare(cols, cols, {})
        assert len(result.matched_columns) == 3
        assert result.missing_from_target == []
        assert result.extra_in_target == []

    def test_realistic_worker_schema(self):
        """Mirrors the actual dbo_workers → gold_workers mapping from the design."""
        source = [
            "WorkerID", "ProjectID", "WorkerCode", "WorkerName",
            "TradeID", "CrewID", "Status", "HireDate", "CreatedAt", "DeletedAt",
        ]
        target = [
            "worker_id", "project_id", "worker_code", "worker_name",
            "trade_id", "crew_id", "status", "hire_date", "created_at",
        ]
        mapping = {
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
        }

        result = SchemaComparator().compare(source, target, mapping)

        assert len(result.matched_columns) == 9
        assert result.missing_from_target == ["DeletedAt"]
        assert result.extra_in_target == []
        # All mapped columns have different names (PascalCase vs snake_case)
        assert len(result.naming_mismatches) == 9

    def test_no_duplicate_columns_in_results(self):
        source = ["A", "B"]
        target = ["a", "b", "c"]
        mapping = {"A": "a", "B": "b"}

        result = SchemaComparator().compare(source, target, mapping)

        all_source_in_result = [s for s, _ in result.matched_columns] + result.missing_from_target
        assert len(all_source_in_result) == len(set(all_source_in_result))

        all_target_in_result = [t for _, t in result.matched_columns] + result.extra_in_target
        assert len(all_target_in_result) == len(set(all_target_in_result))
