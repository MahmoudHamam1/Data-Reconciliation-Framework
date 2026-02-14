# Design Document: Data Reconciliation Framework

## Overview

The Data Reconciliation Framework is a Python application that compares datasets from a SQL Server source system and a Databricks Gold layer target to detect and report all schema, data, and semantic discrepancies. The framework follows a pipeline architecture: Load → Normalize → Compare → Report. Each stage is a composable, independently testable component. The framework supports chunked processing for large datasets and produces structured discrepancy reports with fix recommendations.

### Design Decision: Pipeline Architecture

**Chosen:** Linear pipeline with composable stages (Load → Normalize → Compare → Report)

**Alternatives considered:**
1. **Monolithic script** — Single function that does everything. Rejected: not reusable, not testable, violates separation of concerns.
2. **Event-driven architecture** — Components communicate via events/queues. Rejected: over-engineered for batch comparison; adds complexity without benefit for this use case.
3. **Plugin-based architecture** — Each stage is a dynamically loaded plugin. Rejected: unnecessary indirection for a focused reconciliation tool; configuration-based customization is sufficient.

## Architecture

The system is organized as a four-stage pipeline with a configuration layer that parameterizes each stage.

```mermaid
graph TD
    style A fill:#333,stroke:#666,color:#fff
    style B fill:#333,stroke:#666,color:#fff
    style C fill:#333,stroke:#666,color:#fff
    style D fill:#333,stroke:#666,color:#fff
    style E fill:#333,stroke:#666,color:#fff
    style F fill:#555,stroke:#888,color:#fff
    style G fill:#555,stroke:#888,color:#fff

    A[Configuration] --> B[Loader]
    B --> C[Normalizer]
    C --> D[Comparator]
    D --> E[Reporter]
    F[Source CSV] --> B
    G[Target CSV] --> B
```

### Stage Responsibilities

| Stage | Input | Output | Description |
|-------|-------|--------|-------------|
| Configuration | User params / config file | ReconciliationConfig | Validates and assembles runtime configuration |
| Loader | File paths | Raw DataFrames | Reads source and target CSVs (chunked for large files) |
| Normalizer | Raw DataFrames | Normalized DataFrames | Applies column renaming, UUID lowering, NULL coalescing |
| Comparator | Normalized DataFrames | ComparisonResult | Detects schema diffs, missing/orphaned/matched rows, field mismatches |
| Reporter | ComparisonResult | DiscrepancyReport, FixRecommendations | Formats results as structured data and Markdown |

### Design Decision: Data Processing Library

**Chosen:** pandas with chunked reading via `read_csv(chunksize=N)`

**Alternatives considered:**
1. **PySpark** — Distributed processing engine. Rejected: requires Spark cluster; overkill for CSV-to-CSV comparison; adds deployment complexity.
2. **Polars** — Fast DataFrame library in Rust. Rejected: less mature ecosystem; pandas is the standard for this team's stack and has better chunked CSV support.
3. **Raw Python csv module** — Standard library CSV reader. Rejected: no DataFrame abstractions; would require reimplementing groupby, merge, and comparison logic manually.

## Components and Interfaces

### ReconciliationConfig

Holds all runtime parameters for a reconciliation run.

```python
@dataclass
class NormalizationRule:
    """A single normalization transformation."""
    name: str                    # e.g., "lowercase_uuids", "coalesce_nulls", "rename_columns"
    enabled: bool = True
    params: dict = field(default_factory=dict)  # rule-specific parameters

@dataclass
class FieldValidationRule:
    """A validation rule for a specific column."""
    column: str                  # column name (post-normalization snake_case)
    type: str                    # "uuid" | "date" | "numeric" | "pattern"
    pattern: str | None = None   # regex pattern (for type="pattern")

@dataclass
class ReconciliationConfig:
    source_path: str
    target_path: str
    join_key: str                              # e.g., "worker_id"
    column_mapping: dict[str, str]             # source_col -> target_col mapping
    normalization_rules: list[NormalizationRule]
    soft_delete_column: str | None = None      # e.g., "DeletedAt"
    chunk_size: int = 10_000
    output_format: str = "markdown"            # "markdown" | "json" | "both"
    field_validation_rules: list[FieldValidationRule] = field(default_factory=list)
```

### Loader

```python
class Loader:
    def load(self, path: str, chunk_size: int | None = None) -> pd.DataFrame | Iterator[pd.DataFrame]:
        """Load a CSV file. If chunk_size is set, returns an iterator of DataFrames."""
        ...
    
    def load_full(self, path: str) -> pd.DataFrame:
        """Load entire CSV into memory. Used for small datasets."""
        ...
```

### Normalizer

```python
@dataclass
class UUIDValidationFailure:
    """A single UUID validation failure."""
    row_id: Any              # join key value for the row
    column: str              # column name containing the invalid UUID
    value: str               # the invalid UUID value
    reason: str              # "non_hex_characters" | "invalid_length" | "invalid_format"

@dataclass
class ValidationResult:
    """Aggregated validation results from pre-comparison checks."""
    uuid_failures: list[UUIDValidationFailure] = field(default_factory=list)
    intra_null_inconsistencies: list[dict] = field(default_factory=list)
    # Each dict: {dataset: str, field: str, representations: dict[str, list[Any]]}
    pattern_violations: list[dict] = field(default_factory=list)
    # Each dict: {row_id: Any, column: str, value: str, expected_pattern: str}

class Normalizer:
    def __init__(self, rules: list[NormalizationRule]):
        self.rules = rules
    
    def normalize(self, df: pd.DataFrame, is_source: bool = True) -> pd.DataFrame:
        """Apply all enabled normalization rules to a DataFrame."""
        ...
    
    def rename_columns_to_snake_case(self, df: pd.DataFrame) -> pd.DataFrame:
        """Convert PascalCase column names to snake_case."""
        ...
    
    def lowercase_uuids(self, df: pd.DataFrame, uuid_columns: list[str]) -> pd.DataFrame:
        """Convert UUID column values to lowercase."""
        ...
    
    def coalesce_nulls(self, df: pd.DataFrame) -> pd.DataFrame:
        """Convert 'NULL' strings, empty strings, and whitespace-only to None/NaN."""
        ...
    
    def validate_uuids(self, df: pd.DataFrame, uuid_columns: list[str], join_key: str) -> list[UUIDValidationFailure]:
        """Validate UUID format for specified columns. Returns list of failures."""
        ...
    
    def detect_intra_null_inconsistency(self, df: pd.DataFrame, join_key: str) -> list[dict]:
        """Detect fields where multiple NULL representations coexist in the same column."""
        ...
    
    def validate_patterns(self, df: pd.DataFrame, pattern_rules: list[dict], join_key: str) -> list[dict]:
        """Validate field values against configured patterns (date, numeric, regex)."""
        ...
```

### SchemaComparator

```python
@dataclass
class SchemaResult:
    matched_columns: list[tuple[str, str]]   # (source_col, target_col) pairs
    missing_from_target: list[str]           # columns in source but not target
    extra_in_target: list[str]               # columns in target but not source
    naming_mismatches: list[tuple[str, str]] # (source_name, target_name) convention diffs

class SchemaComparator:
    def compare(
        self, 
        source_columns: list[str], 
        target_columns: list[str], 
        column_mapping: dict[str, str]
    ) -> SchemaResult:
        """Compare schema structure between source and target."""
        ...
```

### DataComparator

```python
@dataclass
class RowClassification:
    missing_rows: pd.DataFrame       # in source, not in target
    orphaned_rows: pd.DataFrame      # in target, not in source
    matched_rows: pd.DataFrame       # in both (merged)
    soft_deleted_exclusions: pd.DataFrame  # soft-deleted in source, absent from target (expected)
    unexpected_soft_deletes: pd.DataFrame  # soft-deleted in source, present in target (unexpected)

@dataclass
class FieldMismatch:
    worker_id: int
    field_name: str
    source_value: any
    target_value: any

@dataclass
class ComparisonResult:
    schema_result: SchemaResult
    row_classification: RowClassification
    field_mismatches: list[FieldMismatch]
    fully_consistent_count: int
    pre_normalization_info: PreNormalizationInfo = field(default_factory=PreNormalizationInfo)
    validation_result: ValidationResult = field(default_factory=ValidationResult)
```

class DataComparator:
    def __init__(self, join_key: str, soft_delete_column: str | None = None):
        self.join_key = join_key
        self.soft_delete_column = soft_delete_column
    
    def classify_rows(
        self, source_df: pd.DataFrame, target_df: pd.DataFrame
    ) -> RowClassification:
        """Classify rows as missing, orphaned, matched, or soft-deleted."""
        ...
    
    def compare_fields(
        self, matched_df: pd.DataFrame, compare_columns: list[str]
    ) -> tuple[list[FieldMismatch], int]:
        """Compare field values for matched rows. Returns mismatches and consistent count."""
        ...
    
    def run(
        self, source_df: pd.DataFrame, target_df: pd.DataFrame, schema_result: SchemaResult
    ) -> ComparisonResult:
        """Full comparison: classify rows then compare fields."""
        ...
```

### Reporter

```python
@dataclass
class Discrepancy:
    category: str          # "schema", "missing_row", "orphaned_row", "field_mismatch", "soft_delete"
    severity: str          # "critical", "warning", "info"
    description: str
    details: dict
    root_cause: str
    fix_recommendation: FixRecommendation | None = None

@dataclass
class FixRecommendation:
    authoritative_system: str    # "source" or "target"
    action: str                  # description of the fix
    downstream_impacts: list[str]

@dataclass
class DiscrepancyReport:
    run_timestamp: str
    source_path: str
    target_path: str
    summary: dict[str, int]      # category -> count
    discrepancies: list[Discrepancy]

class Reporter:
    def build_report(self, comparison: ComparisonResult, config: ReconciliationConfig) -> DiscrepancyReport:
        """Build structured discrepancy report from comparison results."""
        ...
    
    def to_markdown(self, report: DiscrepancyReport) -> str:
        """Render report as Markdown."""
        ...
    
    def to_json(self, report: DiscrepancyReport) -> str:
        """Render report as JSON."""
        ...
    
    def generate_fix_recommendations(self, report: DiscrepancyReport) -> str:
        """Generate fixes.md content from discrepancy report."""
        ...
```

### ReconciliationEngine (Orchestrator)

```python
class ReconciliationEngine:
    def __init__(self, config: ReconciliationConfig):
        self.config = config
        self.loader = Loader()
        self.normalizer = Normalizer(config.normalization_rules)
        self.schema_comparator = SchemaComparator()
        self.data_comparator = DataComparator(config.join_key, config.soft_delete_column)
        self.reporter = Reporter()
    
    def run(self) -> DiscrepancyReport:
        """Execute the full reconciliation pipeline."""
        ...
    
    def run_chunked(self) -> DiscrepancyReport:
        """Execute reconciliation in chunks for large datasets."""
        ...
```

## Data Models

### Input Data Schema

**Source System (SQL Server — dbo_workers):**

| Column | Type | Notes |
|--------|------|-------|
| WorkerID | int | Primary key |
| ProjectID | str (UUID) | UPPERCASE UUIDs |
| WorkerCode | str | Worker identifier code |
| WorkerName | str | Full name |
| TradeID | int/null | May be empty |
| CrewID | int/str/null | May be empty, "NULL" string, or valid int |
| Status | str | "Active" or "Inactive" |
| HireDate | date | ISO format |
| CreatedAt | datetime | ISO format with time |
| DeletedAt | datetime/null | Soft delete timestamp; null if active |

**Target System (Databricks Gold — gold_workers):**

| Column | Type | Notes |
|--------|------|-------|
| worker_id | int | Primary key |
| project_id | str (UUID) | lowercase UUIDs |
| worker_code | str | Worker identifier code |
| worker_name | str | Full name |
| trade_id | int/null | May be empty |
| crew_id | int/null | May be empty |
| status | str | "Active" or "Inactive" |
| hire_date | date | ISO format |
| created_at | datetime | ISO format with time |

### Column Mapping (Source → Target)

```python
DEFAULT_COLUMN_MAPPING = {
    "WorkerID": "worker_id",
    "ProjectID": "project_id",
    "WorkerCode": "worker_code",
    "WorkerName": "worker_name",
    "TradeID": "trade_id",
    "CrewID": "crew_id",
    "Status": "status",
    "HireDate": "hire_date",
    "CreatedAt": "created_at",
    "DeletedAt": None,  # No target equivalent
}
```

### Canonical Form (Post-Normalization)

After normalization, both DataFrames share this schema:

| Column | Type | Normalization Applied |
|--------|------|----------------------|
| worker_id | int | Column rename (source only) |
| project_id | str | Column rename + UUID lowercase |
| worker_code | str | Column rename |
| worker_name | str | Column rename |
| trade_id | float/NaN | Column rename + empty→NaN |
| crew_id | float/NaN | Column rename + "NULL"→NaN + empty→NaN |
| status | str | Column rename |
| hire_date | str | Column rename |
| created_at | str | Column rename |

### Discrepancy Categories

| Category | Severity | Example |
|----------|----------|---------|
| schema_missing_column | critical | DeletedAt missing from target |
| schema_extra_column | warning | Column in target not in source |
| schema_naming_mismatch | info | PascalCase vs snake_case |
| missing_row | critical | Row 1008 not in target |
| orphaned_row | critical | Row 1006 only in target |
| soft_deleted_exclusion | info | Row 1003 soft-deleted, absent from target |
| field_mismatch | warning | Worker 1007 name difference |
| null_handling | info | "NULL" string vs empty vs NaN |
| invalid_uuid | critical | UUID with non-hex chars (e.g., `mnop`) |
| intra_null_inconsistency | warning | Same field uses "" and "NULL" in one dataset |
| pattern_violation | warning | Date field has inconsistent format |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Schema comparison partitions all columns

*For any* two column lists (source and target) and a column mapping, the SchemaResult SHALL partition every column into exactly one of: matched, missing_from_target, or extra_in_target, such that the union of all three sets equals the union of all source and target column names, and no column appears in more than one set.

**Validates: Requirements 1.1, 1.2, 1.3, 1.4**

### Property 2: PascalCase to snake_case normalization

*For any* DataFrame with PascalCase column names, after applying the rename_columns_to_snake_case normalizer, every resulting column name SHALL match the expected snake_case equivalent (e.g., "WorkerName" → "worker_name"), and the number of columns SHALL remain unchanged.

**Validates: Requirements 2.1**

### Property 3: UUID lowercase normalization

*For any* UUID string (regardless of original casing — upper, lower, or mixed), after applying the lowercase_uuids normalizer, the result SHALL equal the original UUID converted to lowercase, and the result SHALL still be a valid UUID.

**Validates: Requirements 2.2**

### Property 4: NULL coalescing normalization

*For any* string that is empty, composed entirely of whitespace characters, or equal to the literal "NULL", after applying the coalesce_nulls normalizer, the result SHALL be Python None (NaN in pandas). Conversely, for any string that is none of these, the result SHALL be unchanged.

**Validates: Requirements 2.3, 2.4, 2.5, 2.6**

### Property 5: Non-null non-UUID value preservation

*For any* value that is not null-like (not empty, not whitespace-only, not "NULL" string) and not a UUID, after applying all normalization rules, the value SHALL be identical to the original.

**Validates: Requirements 2.6**

### Property 6: Row classification is a complete partition

*For any* two DataFrames with a shared join key column, the row classification SHALL produce sets (missing_rows, orphaned_rows, matched_rows) whose join key values form a partition of the union of all source and target join key values. Every source-only key appears in missing_rows, every target-only key appears in orphaned_rows, and every shared key appears in matched_rows.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 7: Field mismatch detection completeness

*For any* pair of matched rows (same join key, after normalization), every field that differs between source and target SHALL appear in the field_mismatches list, and every field that is identical SHALL NOT appear. The count of mismatched fields plus consistent fields SHALL equal the total number of compared columns.

**Validates: Requirements 4.1, 4.2**

### Property 8: Soft delete classification correctness

*For any* source DataFrame with a DeletedAt column and any target DataFrame, a source row with non-null DeletedAt that is absent from target SHALL be classified as soft_deleted_exclusion (not missing_row), a source row with non-null DeletedAt that IS present in target SHALL be classified as unexpected_soft_delete, and a source row with null DeletedAt that is absent from target SHALL be classified as missing_row.

**Validates: Requirements 5.1, 5.2, 5.3**

### Property 9: Report summary counts match actual discrepancy counts

*For any* DiscrepancyReport, the summary dict's count for each category SHALL equal the actual number of Discrepancy objects with that category in the discrepancies list.

**Validates: Requirements 6.2**

### Property 10: Report completeness — every discrepancy has a root cause

*For any* ComparisonResult that produces discrepancies, every Discrepancy in the resulting DiscrepancyReport SHALL have a non-empty root_cause string.

**Validates: Requirements 6.1, 6.3**

### Property 11: Report serialization round trip

*For any* DiscrepancyReport, serializing to JSON and then deserializing back SHALL produce a report with identical summary counts and discrepancy count.

**Validates: Requirements 6.4**

### Property 12: Fix recommendation completeness

*For any* Discrepancy that has a fix_recommendation, the FixRecommendation SHALL have a non-empty authoritative_system, a non-empty action string, and a non-empty downstream_impacts list.

**Validates: Requirements 7.1, 7.2, 7.3**

### Property 13: Invalid configuration raises descriptive error

*For any* ReconciliationConfig where a required field (source_path, target_path, join_key) is set to None or empty string, constructing or validating the config SHALL raise an error whose message contains the name of the missing field.

**Validates: Requirements 8.3**

### Property 14: Chunked processing equivalence

*For any* pair of source and target DataFrames, running the reconciliation with chunked processing (any chunk_size > 0) SHALL produce the same set of discrepancies (same categories, same worker_ids, same field mismatches) as running with full in-memory processing.

**Validates: Requirements 9.1**

### Property 15: UUID format validation

*For any* string value in a UUID column, the UUID validator SHALL correctly classify it as valid if and only if it matches the regex `^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`. Invalid values (non-hex characters, wrong length, wrong segment structure) SHALL produce a UUIDValidationFailure containing the row identifier, column name, invalid value, and reason.

**Validates: Requirements 12.1, 12.2, 12.3**

### Property 16: Intra-dataset NULL consistency detection

*For any* DataFrame where a single column contains both empty-string values and "NULL"-string values (or any two distinct null-like representations), the intra-null consistency detector SHALL flag the column and report the distinct representations found along with the row identifiers exhibiting each representation. Conversely, for any DataFrame where each column uses at most one null-like representation, no inconsistency SHALL be reported.

**Validates: Requirements 13.1, 13.2, 13.4**

### Property 17: Soft delete recommendations contain actionable options

*For any* soft-deleted exclusion discrepancy, the fix recommendation SHALL contain all three actionable options: flag the record as deleted in the target, explicitly exclude the record, or archive the record. The recommendation SHALL NOT contain "No action needed".

**Validates: Requirements 14.3, 14.4**

### Property 18: Data type and pattern validation

*For any* column with a configured validation rule (date, numeric, or regex pattern), and for any value in that column that does not conform to the rule, the pattern validator SHALL produce a violation entry containing the row identifier, column name, invalid value, and expected pattern. Conversely, conforming values SHALL NOT produce violations.

**Validates: Requirements 15.2, 15.3, 15.4, 15.5**

## Error Handling

### Configuration Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| Missing source_path or target_path | Raise `ConfigurationError` with field name | 8.3 |
| Missing join_key | Raise `ConfigurationError` with field name | 8.3 |
| Invalid file path (file not found) | Raise `FileNotFoundError` with path | 8.3 |
| Invalid column mapping (source col doesn't exist) | Raise `SchemaError` listing invalid columns | 1.4 |

### Data Loading Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| Corrupted CSV mid-stream | Log error with chunk offset, continue processing | 9.5 |
| Empty file | Return empty DataFrame, report as warning | 9.5 |
| Encoding errors | Attempt UTF-8, fall back to latin-1, log warning | 9.5 |

### Comparison Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| Join key column missing from data | Raise `SchemaError` identifying the missing key | 3.4 |
| Type mismatch on join key | Attempt type coercion, raise `TypeError` if impossible | 4.1 |

### Validation Errors

| Error Condition | Behavior | Requirements |
|----------------|----------|--------------|
| Invalid UUID format detected | Add to ValidationResult.uuid_failures, continue processing | 12.1, 12.2, 12.3 |
| Intra-dataset NULL inconsistency | Add to ValidationResult.intra_null_inconsistencies, continue processing | 13.1, 13.2 |
| Pattern/type validation failure | Add to ValidationResult.pattern_violations, continue processing | 15.2, 15.3, 15.4 |
| Invalid regex in FieldValidationRule | Raise `ConfigurationError` with the invalid pattern | 15.4 |

### Design Decision: Error Strategy

**Chosen:** Fail-fast for configuration errors, continue-on-error for data processing

**Alternatives considered:**
1. **Fail-fast everywhere** — Stop on first error. Rejected: for large datasets, a single corrupted row shouldn't abort the entire run.
2. **Continue-on-error everywhere** — Never raise exceptions. Rejected: invalid configuration should be caught immediately, not discovered after processing millions of rows.
3. **Error accumulation with threshold** — Collect errors up to a limit then abort. Rejected: adds complexity; the two-tier approach (fail-fast config, continue data) is simpler and covers the real use cases.

## Testing Strategy

### Property-Based Testing

**Library:** [Hypothesis](https://hypothesis.readthedocs.io/) for Python

**Configuration:**
- Minimum 100 examples per property test
- Each test tagged with: `Feature: data-reconciliation, Property {N}: {title}`
- Use `@given` decorator with custom strategies for DataFrames, UUIDs, column names

**Custom Strategies Needed:**
- `pascal_case_names()` — generates valid PascalCase column names
- `snake_case_names()` — generates valid snake_case column names
- `uuid_strings(casing)` — generates UUID strings with specified casing
- `null_like_values()` — generates empty strings, whitespace, "NULL" literals
- `worker_dataframes(n_rows, columns)` — generates DataFrames matching the worker schema
- `source_target_pairs(overlap_ratio)` — generates paired DataFrames with controlled overlap

**Property Tests (18 properties from Correctness Properties section):**

Each property from the design document maps to exactly one Hypothesis test:

| Property | Test | Strategy |
|----------|------|----------|
| P1: Schema partition | `test_schema_comparison_partitions_all_columns` | Random column lists |
| P2: PascalCase→snake_case | `test_pascal_to_snake_case_normalization` | Random PascalCase names |
| P3: UUID lowercase | `test_uuid_lowercase_normalization` | Random UUID strings |
| P4: NULL coalescing | `test_null_coalescing` | Null-like value strategy |
| P5: Value preservation | `test_non_null_non_uuid_preservation` | Random non-null non-UUID strings |
| P6: Row classification partition | `test_row_classification_is_partition` | Source/target DataFrame pairs |
| P7: Field mismatch completeness | `test_field_mismatch_detection` | Matched row pairs with injected diffs |
| P8: Soft delete classification | `test_soft_delete_classification` | DataFrames with DeletedAt column |
| P9: Summary count invariant | `test_summary_counts_match` | Random ComparisonResults |
| P10: Root cause completeness | `test_every_discrepancy_has_root_cause` | Random ComparisonResults |
| P11: Report round trip | `test_report_json_round_trip` | Random DiscrepancyReports |
| P12: Fix recommendation fields | `test_fix_recommendation_completeness` | Random Discrepancies |
| P13: Config validation | `test_invalid_config_raises_error` | Configs with missing fields |
| P14: Chunked equivalence | `test_chunked_equals_full` | DataFrame pairs of varying sizes |
| P15: UUID format validation | `test_uuid_format_validation` | Random strings (valid/invalid UUIDs) |
| P16: Intra-NULL consistency | `test_intra_null_consistency_detection` | DataFrames with mixed NULL representations |
| P17: Soft delete recommendations | `test_soft_delete_recommendations_actionable` | Soft-deleted exclusion discrepancies |
| P18: Pattern validation | `test_data_type_pattern_validation` | DataFrames with configured validation rules |

### Unit Testing

**Library:** pytest

**Focus areas (complementary to property tests):**
- Specific known discrepancies from the actual dbo_workers.csv and gold_workers.csv data
- Edge cases: empty DataFrames, single-row DataFrames, all-matching data
- Integration test: full pipeline run with the provided sample data, verifying all known discrepancies including new validation findings
- Error condition tests: corrupted files, missing columns, invalid configs
- Markdown and JSON output format validation
- UUID validation: test with the known invalid UUID `c9d8e7f6-abcd-1234-5678-mnop12345678` in gold_workers.csv
- Intra-NULL consistency: test with crew_id having both "NULL" string (row 1003) and empty string (row 1005) in dbo_workers.csv
- Enhanced soft delete recommendations: verify recommendation text contains flag/exclude/archive options
- Pattern validation: test worker_code pattern "W-\\d{3}" against sample data

### Design Decision: Testing Framework

**Chosen:** Hypothesis for property-based testing + pytest for unit tests

**Alternatives considered:**
1. **Only pytest with parameterized tests** — Rejected: parameterized tests only cover the cases you think of; property tests find edge cases you don't.
2. **QuickCheck via pyqcheck** — Rejected: less mature Python ecosystem; Hypothesis is the standard PBT library for Python with better pandas integration.
3. **Custom random testing** — Rejected: reinventing the wheel; Hypothesis handles shrinking, reproducibility, and database of failing examples out of the box.
