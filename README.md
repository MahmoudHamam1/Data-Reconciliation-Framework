# Data Reconciliation Framework

A reusable Python framework for comparing datasets between a SQL Server source system and a Databricks Gold layer target. Detects schema differences, data mismatches, missing/orphaned rows, normalization issues (UUID casing, NULL handling, soft deletes), invalid UUID formats, intra-dataset NULL inconsistencies, and data type/pattern violations. Produces structured discrepancy reports with fix recommendations.

Built around a five-stage pipeline: **Load → Normalize → Validate → Compare → Report**.

## Setup

**Requirements:** Python 3.10+

```bash
# Clone the repository
git clone https://github.com/MahmoudHamam1/Data-Reconciliation-Framework.git
cd data-reconciliation

# Install dependencies
pip install -r requirements.txt
```

Dependencies:
- `pandas >= 2.0.0` — DataFrame processing and chunked CSV reading
- `hypothesis >= 6.0.0` — Property-based testing
- `pytest >= 7.0.0` — Test runner

## Usage

### Basic Run

```bash
python reconcile.py \
  --source data/dbo_workers.csv \
  --target data/gold_workers.csv \
  --join-key worker_id
```

This produces three output files in the current directory:
- `discrepancy_report.md` — Markdown discrepancy report
- `discrepancy_report.json` — JSON discrepancy report
- `fixes.md` — Fix recommendations for each discrepancy

### All CLI Options

```bash
python reconcile.py \
  --source <path>              # Path to the source CSV file (required)
  --target <path>              # Path to the target CSV file (required)
  --join-key <column>          # Column used as the join key (required)
  --chunk-size <int>           # Rows per chunk, default: 10000
  --output-format <format>     # "markdown", "json", or "both" (default: both)
  --soft-delete-column <col>   # Column indicating soft deletes (e.g., DeletedAt)
  --uuid-columns <cols>        # Comma-separated UUID columns to lowercase
  --output-dir <dir>           # Output directory, default: current directory
  --sync-direction <dir>       # "source_to_target", "target_to_source", or "bidirectional"
  --source-system-name <name>  # Display name for source system (default: source)
  --target-system-name <name>  # Display name for target system (default: target)
```

### Examples

**Bidirectional sync with named systems:**

```bash
python reconcile.py \
  --source data/dbo_workers.csv \
  --target data/gold_workers.csv \
  --join-key worker_id \
  --soft-delete-column DeletedAt \
  --uuid-columns project_id \
  --sync-direction bidirectional \
  --source-system-name "Azure DB" \
  --target-system-name "TimescaleDB"
```

**Compare with soft delete handling and UUID normalization:**

```bash
python reconcile.py \
  --source data/dbo_workers.csv \
  --target data/gold_workers.csv \
  --join-key worker_id \
  --soft-delete-column DeletedAt \
  --uuid-columns project_id
```

**JSON-only output to a specific directory:**

```bash
python reconcile.py \
  --source data/dbo_workers.csv \
  --target data/gold_workers.csv \
  --join-key worker_id \
  --output-format json \
  --output-dir reports/
```

**Large dataset with custom chunk size:**

```bash
python reconcile.py \
  --source data/large_source.csv \
  --target data/large_target.csv \
  --join-key id \
  --chunk-size 50000
```

## Project Structure

```
├── reconcile/                    # Core framework package
│   ├── __init__.py
│   ├── config.py                 # ReconciliationConfig, NormalizationRule, FieldValidationRule
│   ├── loader.py                 # CSV loading with chunked read support
│   ├── normalizer.py             # Column renaming, UUID lowering, NULL coalescing, validation
│   ├── schema_comparator.py      # Schema diff: matched, missing, extra columns
│   ├── data_comparator.py        # Row classification, field comparison, validation dataclasses
│   ├── reporter.py               # Report generation (Markdown, JSON, fix recommendations)
│   └── engine.py                 # ReconciliationEngine orchestrator
├── tests/                        # Test suite
│   ├── conftest.py               # Shared fixtures
│   ├── strategies.py             # Hypothesis custom strategies for property tests
│   ├── test_config.py            # Config unit tests
│   ├── test_normalizer.py        # Normalizer unit tests
│   ├── test_schema_comparator.py # Schema comparator unit tests
│   ├── test_data_comparator.py   # Data comparator unit tests
│   ├── test_reporter.py          # Reporter unit tests
│   ├── test_loader.py            # Loader unit tests
│   ├── test_engine.py            # Engine integration tests
│   ├── test_cli.py               # CLI entry point tests
│   ├── test_property_config.py   # Property: invalid config raises error
│   ├── test_property_normalizer.py   # Properties: snake_case, UUID, NULL, preservation
│   ├── test_property_schema.py       # Property: schema partition completeness
│   ├── test_property_data_comparator.py  # Properties: row classification, field mismatch, soft delete
│   ├── test_property_reporter.py     # Properties: summary counts, root cause, round trip, fix recs
│   ├── test_property_engine.py       # Property: chunked processing equivalence
│   ├── test_property_validation.py   # Properties: UUID format, intra-NULL, soft delete recs, patterns
│   └── test_validation.py            # Unit tests: UUID, intra-NULL, pattern validation
├── data/                         # Sample datasets
│   ├── dbo_workers.csv           # Source system (SQL Server)
│   └── gold_workers.csv          # Target system (Databricks Gold)
├── reconcile.py                  # CLI entry point
├── requirements.txt              # Python dependencies
├── discrepancy_report.md         # Generated Markdown report
├── discrepancy_report.json       # Generated JSON report
├── fixes.md                      # Generated fix recommendations
├── pipeline.md                   # Automated monitoring pipeline proposal
├── flow.md                       # Mermaid flow diagram of the pipeline
└── prompts.md                    # Interaction log
```

## Configuration Reference

### ReconciliationConfig

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `source_path` | `str` | *(required)* | Path to the source CSV file |
| `target_path` | `str` | *(required)* | Path to the target CSV file |
| `join_key` | `str` | *(required)* | Column name used to match rows between systems |
| `column_mapping` | `dict[str, str]` | `{}` | Explicit source→target column name mapping |
| `normalization_rules` | `list[NormalizationRule]` | `[]` | List of normalization transformations to apply |
| `soft_delete_column` | `str \| None` | `None` | Column indicating soft deletes (e.g., `DeletedAt`) |
| `chunk_size` | `int` | `10000` | Number of rows per chunk for large dataset processing |
| `output_format` | `str` | `"markdown"` | Output format: `"markdown"`, `"json"`, or `"both"` |
| `field_validation_rules` | `list[FieldValidationRule]` | `[]` | List of field validation rules (UUID, date, numeric, pattern) |
| `sync_direction` | `str` | `"source_to_target"` | Sync direction: `"source_to_target"`, `"target_to_source"`, or `"bidirectional"`. Bidirectional mode annotates missing/orphaned rows with directional sync failure info |
| `source_system_name` | `str` | `"source"` | Display name for the source system in reports (used in descriptions and fix recommendations) |
| `target_system_name` | `str` | `"target"` | Display name for the target system in reports (used in descriptions and fix recommendations) |

### Normalization Rules

| Rule Name | Description | Parameters |
|-----------|-------------|------------|
| `rename_columns` | Converts PascalCase column names to snake_case | None |
| `coalesce_nulls` | Converts `"NULL"` strings, empty strings, and whitespace-only values to `None`/`NaN` | None |
| `lowercase_uuids` | Converts UUID column values to lowercase | `uuid_columns`: list of column names |

All three rules are enabled by default when using the CLI. UUID lowering is activated when `--uuid-columns` is provided.

### Validation

In addition to normalization, the framework automatically runs validation checks:

| Check | Trigger | Severity |
|-------|---------|----------|
| UUID format validation | UUID columns configured via `--uuid-columns` | Critical |
| Intra-dataset NULL consistency | Always (both source and target) | Warning |
| Data type/pattern validation | When `field_validation_rules` configured programmatically | Warning |

UUID validation checks the 8-4-4-4-12 hex format and flags non-hex characters, invalid length, or structural issues. Intra-NULL detection flags columns where multiple NULL representations coexist (e.g., empty string and "NULL" string in the same column).

### Programmatic Usage

```python
from reconcile.config import ReconciliationConfig, NormalizationRule
from reconcile.engine import ReconciliationEngine

config = ReconciliationConfig(
    source_path="data/dbo_workers.csv",
    target_path="data/gold_workers.csv",
    join_key="worker_id",
    soft_delete_column="DeletedAt",
    normalization_rules=[
        NormalizationRule(name="rename_columns"),
        NormalizationRule(name="coalesce_nulls"),
        NormalizationRule(
            name="lowercase_uuids",
            params={"uuid_columns": ["project_id"]},
        ),
    ],
    chunk_size=10_000,
    output_format="both",
)

engine = ReconciliationEngine(config)
report = engine.run()  # or engine.run_chunked() for large datasets

# Access results
print(report.summary)           # {"missing_row": 1, "orphaned_row": 1, ...}
print(len(report.discrepancies)) # Total discrepancy count
```

## Testing

### Run All Tests

```bash
pytest
```

### Run Unit Tests Only

```bash
pytest tests/ -k "not test_property"
```

### Run Property-Based Tests Only

```bash
pytest tests/ -k "test_property"
```

### Run a Specific Test File

```bash
pytest tests/test_normalizer.py -v
```

The test suite includes 18 property-based tests (using Hypothesis) that validate correctness properties across randomized inputs, plus unit tests covering specific examples, edge cases, and integration scenarios. Total: 188 tests.

## Output Files

| File | Format | Description |
|------|--------|-------------|
| `discrepancy_report.md` | Markdown | Human-readable report with summary, schema diffs, row classifications, field mismatches, and root cause annotations |
| `discrepancy_report.json` | JSON | Machine-readable structured report for programmatic consumption |
| `fixes.md` | Markdown | Fix recommendations specifying authoritative system, required action, and downstream impacts for each discrepancy |

## Architecture

The framework follows a linear pipeline architecture with composable, independently testable stages:

```
CLI → Config → Loader → Normalizer → Validator → Schema Comparator → Data Comparator → Reporter → Output Files
```

| Stage | Responsibility |
|-------|---------------|
| **Config** | Validates and assembles runtime parameters |
| **Loader** | Reads source and target CSVs (supports chunked reads for large files) |
| **Normalizer** | Applies column renaming, UUID lowering, NULL coalescing |
| **Validator** | Validates UUID format, detects intra-dataset NULL inconsistencies, checks data type/pattern conformance |
| **Schema Comparator** | Detects matched, missing, and extra columns; naming convention mismatches |
| **Data Comparator** | Classifies rows (missing, orphaned, matched, soft-deleted) and compares field values |
| **Reporter** | Builds structured discrepancy reports with root cause annotations and fix recommendations |

For detailed diagrams, see:
- [`flow.md`](flow.md) — Mermaid flow diagram of the Python implementation pipeline
- [`pipeline.md`](pipeline.md) — Automated monitoring pipeline proposal with scheduling, alerting, and orchestration integration

## License

This project is provided as-is for internal data engineering use.
