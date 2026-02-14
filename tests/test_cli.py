"""Tests for the reconcile.py CLI entry point."""

import argparse
import os
import tempfile

import pytest

from reconcile import __init__  # noqa: F401 — ensure package is importable

# Import the CLI module
import reconcile as _pkg  # noqa: F811
import importlib
import sys


@pytest.fixture
def cli_module():
    """Import reconcile.py as a module (it lives at the project root, not inside the package)."""
    spec = importlib.util.spec_from_file_location("reconcile_cli", "reconcile.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestBuildParser:
    """Tests for the argument parser construction."""

    def test_parser_returns_argparse_instance(self, cli_module):
        parser = cli_module.build_parser()
        assert isinstance(parser, argparse.ArgumentParser)

    def test_required_arguments(self, cli_module):
        parser = cli_module.build_parser()
        # Should fail without required args
        with pytest.raises(SystemExit):
            parser.parse_args([])

    def test_parse_minimal_args(self, cli_module):
        parser = cli_module.build_parser()
        args = parser.parse_args([
            "--source", "src.csv",
            "--target", "tgt.csv",
            "--join-key", "id",
        ])
        assert args.source == "src.csv"
        assert args.target == "tgt.csv"
        assert args.join_key == "id"

    def test_default_values(self, cli_module):
        parser = cli_module.build_parser()
        args = parser.parse_args([
            "--source", "s.csv",
            "--target", "t.csv",
            "--join-key", "k",
        ])
        assert args.chunk_size == 10_000
        assert args.output_format == "both"
        assert args.soft_delete_column is None
        assert args.uuid_columns is None
        assert args.output_dir == "."

    def test_all_optional_arguments(self, cli_module):
        parser = cli_module.build_parser()
        args = parser.parse_args([
            "--source", "s.csv",
            "--target", "t.csv",
            "--join-key", "worker_id",
            "--chunk-size", "5000",
            "--output-format", "json",
            "--soft-delete-column", "DeletedAt",
            "--uuid-columns", "project_id,other_id",
            "--output-dir", "/tmp/out",
        ])
        assert args.chunk_size == 5000
        assert args.output_format == "json"
        assert args.soft_delete_column == "DeletedAt"
        assert args.uuid_columns == "project_id,other_id"
        assert args.output_dir == "/tmp/out"

    def test_invalid_output_format_rejected(self, cli_module):
        parser = cli_module.build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args([
                "--source", "s.csv",
                "--target", "t.csv",
                "--join-key", "k",
                "--output-format", "xml",
            ])


class TestBuildNormalizationRules:
    """Tests for normalization rule construction from CLI args."""

    def test_default_rules_without_uuid_columns(self, cli_module):
        parser = cli_module.build_parser()
        args = parser.parse_args([
            "--source", "s.csv",
            "--target", "t.csv",
            "--join-key", "k",
        ])
        rules = cli_module.build_normalization_rules(args)
        names = [r.name for r in rules]
        assert "rename_columns" in names
        assert "coalesce_nulls" in names
        assert "lowercase_uuids" not in names

    def test_uuid_columns_adds_rule(self, cli_module):
        parser = cli_module.build_parser()
        args = parser.parse_args([
            "--source", "s.csv",
            "--target", "t.csv",
            "--join-key", "k",
            "--uuid-columns", "project_id,other_id",
        ])
        rules = cli_module.build_normalization_rules(args)
        uuid_rules = [r for r in rules if r.name == "lowercase_uuids"]
        assert len(uuid_rules) == 1
        assert uuid_rules[0].params["uuid_columns"] == ["project_id", "other_id"]


class TestMainIntegration:
    """Integration test: run main() against sample CSV data."""

    def test_main_runs_with_sample_data(self, cli_module):
        """Verify main() completes successfully with sample data if available."""
        src = "data/dbo_workers.csv"
        tgt = "data/gold_workers.csv"
        if not (os.path.exists(src) and os.path.exists(tgt)):
            pytest.skip("Sample data files not present")

        with tempfile.TemporaryDirectory() as tmpdir:
            rc = cli_module.main([
                "--source", src,
                "--target", tgt,
                "--join-key", "worker_id",
                "--soft-delete-column", "DeletedAt",
                "--uuid-columns", "project_id",
                "--output-dir", tmpdir,
            ])
            assert rc == 0
            assert os.path.exists(os.path.join(tmpdir, "discrepancy_report.md"))
            assert os.path.exists(os.path.join(tmpdir, "discrepancy_report.json"))
            assert os.path.exists(os.path.join(tmpdir, "fixes.md"))
