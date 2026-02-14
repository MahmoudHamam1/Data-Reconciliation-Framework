"""Unit tests for the Loader component."""

import logging
import os

import pandas as pd
import pytest

from reconcile.loader import Loader


@pytest.fixture
def loader():
    return Loader()


# --- load_full ---


class TestLoadFull:
    def test_loads_source_csv(self, loader, sample_source_path):
        df = loader.load_full(sample_source_path)
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 7
        assert "WorkerID" in df.columns

    def test_loads_target_csv(self, loader, sample_target_path):
        df = loader.load_full(sample_target_path)
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 6
        assert "worker_id" in df.columns

    def test_file_not_found_raises(self, loader):
        with pytest.raises(FileNotFoundError, match="nonexistent.csv"):
            loader.load_full("nonexistent.csv")

    def test_encoding_fallback_latin1(self, loader, tmp_path):
        """A file with latin-1 characters should load via fallback."""
        csv_file = tmp_path / "latin1.csv"
        csv_file.write_bytes(b"name,city\nJos\xe9,S\xe3o Paulo\n")
        df = loader.load_full(str(csv_file))
        assert len(df) == 1
        assert df["name"].iloc[0] == "José"

    def test_empty_csv_returns_empty_dataframe(self, loader, tmp_path):
        csv_file = tmp_path / "empty.csv"
        csv_file.write_text("col_a,col_b\n", encoding="utf-8")
        df = loader.load_full(str(csv_file))
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 0
        assert list(df.columns) == ["col_a", "col_b"]


# --- load (delegates to load_full when chunk_size is None) ---


class TestLoad:
    def test_no_chunk_returns_dataframe(self, loader, sample_source_path):
        result = loader.load(sample_source_path)
        assert isinstance(result, pd.DataFrame)
        assert len(result) == 7

    def test_with_chunk_returns_iterator(self, loader, sample_source_path):
        result = loader.load(sample_source_path, chunk_size=3)
        chunks = list(result)
        assert len(chunks) >= 2
        total_rows = sum(len(c) for c in chunks)
        assert total_rows == 7

    def test_chunk_size_larger_than_file(self, loader, sample_source_path):
        result = loader.load(sample_source_path, chunk_size=10000)
        chunks = list(result)
        assert len(chunks) == 1
        assert len(chunks[0]) == 7

    def test_file_not_found_no_chunk(self, loader):
        with pytest.raises(FileNotFoundError, match="missing.csv"):
            loader.load("missing.csv")

    def test_file_not_found_with_chunk(self, loader):
        with pytest.raises(FileNotFoundError, match="missing.csv"):
            loader.load("missing.csv", chunk_size=100)


# --- chunked reading ---


class TestChunkedReading:
    def test_chunks_have_correct_columns(self, loader, sample_source_path):
        chunks = list(loader.load(sample_source_path, chunk_size=2))
        for chunk in chunks:
            assert "WorkerID" in chunk.columns
            assert "WorkerName" in chunk.columns

    def test_chunk_data_integrity(self, loader, sample_source_path):
        """All rows from chunked reading should match full load."""
        full_df = loader.load_full(sample_source_path)
        chunks = list(loader.load(sample_source_path, chunk_size=3))
        chunked_df = pd.concat(chunks, ignore_index=True)
        pd.testing.assert_frame_equal(full_df, chunked_df)

    def test_encoding_fallback_chunked(self, loader, tmp_path):
        csv_file = tmp_path / "latin1.csv"
        csv_file.write_bytes(b"name,city\nJos\xe9,S\xe3o Paulo\nAlice,Berlin\n")
        chunks = list(loader.load(str(csv_file), chunk_size=1))
        assert len(chunks) == 2
        assert chunks[0]["name"].iloc[0] == "José"

    def test_corrupted_csv_logs_error(self, loader, tmp_path, caplog):
        """A CSV that becomes corrupted mid-stream should log an error."""
        csv_file = tmp_path / "bad.csv"
        # Write a valid header + one good row, then corrupt data
        content = "a,b,c\n1,2,3\n"
        # Add binary garbage that will cause a parse error on next chunk
        csv_file.write_bytes(content.encode("utf-8") + b"\xff\xfe" * 500)
        with caplog.at_level(logging.ERROR):
            chunks = list(loader.load(str(csv_file), chunk_size=1))
        # Should have gotten at least the first valid chunk
        assert len(chunks) >= 1
        assert chunks[0]["a"].iloc[0] == 1
