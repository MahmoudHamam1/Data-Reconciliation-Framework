# Project Structure

```
├── reconcile.py                  # CLI entry point (argparse-based)
├── reconcile/                    # Core framework package
│   ├── __init__.py
│   ├── config.py                 # ReconciliationConfig, NormalizationRule, FieldValidationRule dataclasses
│   ├── loader.py                 # CSV loading (full + chunked iterator)
│   ├── normalizer.py             # Column renaming, UUID lowering, NULL coalescing, validation helpers
│   ├── schema_comparator.py      # Schema diff: matched/missing/extra columns
│   ├── data_comparator.py        # Row classification, field comparison, result dataclasses
│   ├── reporter.py               # Report generation (Markdown, JSON, fix recommendations)
│   └── engine.py                 # ReconciliationEngine — orchestrates the full pipeline
├── tests/                        # Test suite
│   ├── conftest.py               # Shared pytest fixtures
│   ├── strategies.py             # Hypothesis custom strategies
│   ├── test_<module>.py          # Unit tests per module
│   └── test_property_<module>.py # Property-based tests per module
├── data/                         # Sample CSV datasets
│   ├── dbo_workers.csv           # Source (SQL Server)
│   └── gold_workers.csv          # Target (Databricks Gold)
├── requirements.txt              # Python dependencies
├── discrepancy_report.md         # Generated output — Markdown report
├── discrepancy_report.json       # Generated output — JSON report
├── fixes.md                      # Generated output — fix recommendations
├── flow.md                       # Mermaid pipeline diagram
└── pipeline.md                   # Automated monitoring pipeline proposal
```

## Architecture Notes

- Each pipeline stage is a separate class in its own module under `reconcile/`
- `ReconciliationEngine` in `engine.py` is the orchestrator — it wires all stages together
- Data flows linearly: Config → Loader → Normalizer → SchemaComparator → DataComparator → Reporter
- Result types are dataclasses defined alongside their producing component (e.g., `ComparisonResult` in `data_comparator.py`, `DiscrepancyReport` in `reporter.py`)
- The CLI (`reconcile.py`) is a thin wrapper that builds config from args and delegates to the engine
- No external service dependencies — operates entirely on local CSV files
