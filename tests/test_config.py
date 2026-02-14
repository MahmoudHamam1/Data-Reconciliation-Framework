"""Unit tests for ReconciliationConfig and NormalizationRule."""

import pytest

from reconcile.config import ConfigurationError, NormalizationRule, ReconciliationConfig


class TestNormalizationRule:
    def test_defaults(self):
        rule = NormalizationRule(name="lowercase_uuids")
        assert rule.name == "lowercase_uuids"
        assert rule.enabled is True
        assert rule.params == {}

    def test_custom_params(self):
        rule = NormalizationRule(
            name="rename_columns", enabled=False, params={"mapping": {"A": "a"}}
        )
        assert rule.enabled is False
        assert rule.params == {"mapping": {"A": "a"}}


class TestReconciliationConfig:
    def test_valid_config(self):
        cfg = ReconciliationConfig(
            source_path="src.csv",
            target_path="tgt.csv",
            join_key="worker_id",
        )
        assert cfg.source_path == "src.csv"
        assert cfg.column_mapping == {}
        assert cfg.normalization_rules == []
        assert cfg.soft_delete_column is None
        assert cfg.chunk_size == 10_000
        assert cfg.output_format == "markdown"

    def test_missing_source_path_raises(self):
        with pytest.raises(ConfigurationError, match="source_path"):
            ReconciliationConfig(source_path="", target_path="t.csv", join_key="id")

    def test_missing_target_path_raises(self):
        with pytest.raises(ConfigurationError, match="target_path"):
            ReconciliationConfig(source_path="s.csv", target_path="", join_key="id")

    def test_missing_join_key_raises(self):
        with pytest.raises(ConfigurationError, match="join_key"):
            ReconciliationConfig(source_path="s.csv", target_path="t.csv", join_key="")

    def test_whitespace_only_fields_raise(self):
        with pytest.raises(ConfigurationError, match="source_path"):
            ReconciliationConfig(source_path="   ", target_path="t.csv", join_key="id")

    def test_defaults_for_optional_fields(self):
        cfg = ReconciliationConfig(
            source_path="s.csv", target_path="t.csv", join_key="id"
        )
        assert cfg.column_mapping == {}
        assert cfg.normalization_rules == []

    def test_custom_optional_fields(self):
        rules = [NormalizationRule(name="coalesce_nulls")]
        cfg = ReconciliationConfig(
            source_path="s.csv",
            target_path="t.csv",
            join_key="id",
            column_mapping={"A": "a"},
            normalization_rules=rules,
            soft_delete_column="DeletedAt",
            chunk_size=5000,
            output_format="json",
        )
        assert cfg.column_mapping == {"A": "a"}
        assert len(cfg.normalization_rules) == 1
        assert cfg.soft_delete_column == "DeletedAt"
        assert cfg.chunk_size == 5000
        assert cfg.output_format == "json"
