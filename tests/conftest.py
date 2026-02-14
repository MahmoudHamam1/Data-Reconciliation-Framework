"""Shared pytest fixtures for the data reconciliation test suite."""

import pytest
import pandas as pd


@pytest.fixture
def sample_source_path():
    """Path to the sample source CSV."""
    return "data/dbo_workers.csv"


@pytest.fixture
def sample_target_path():
    """Path to the sample target CSV."""
    return "data/gold_workers.csv"
