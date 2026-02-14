# Implementation Plan: Data Reconciliation Framework

## Overview

Implement a reusable Python reconciliation framework following the pipeline architecture (Load → Normalize → Compare → Report). Tasks are ordered so each builds on the previous, with property tests and unit tests woven in close to the code they validate. Documentation deliverables (discrepancy_report.md, fixes.md, pipeline.md, flow.md, README.md, prompts.md) are generated after the core engine is complete.

## Tasks

- [x] 1. Set up project structure and configuration
  - [x] 1.1 Create project directory structure and install dependencies
    - Create `reconcile/` package with `__init__.py`, `config.py`, `loader.py`, `normalizer.py`, `schema_comparator.py`, `data_comparator.py`, `reporter.py`, `engine.py`
    - Create `tests/` directory with `conftest.py` and `strategies.py` for Hypothesis custom strategies
    - Create `requirements.txt` with pandas, hypothesis, pytest dependencies
    - _Requirements: 8.4_
  - [x] 1.2 Implement ReconciliationConfig and NormalizationRule dataclasses in `config.py`
    - Implement `ReconciliationConfig` and `NormalizationRule` dataclasses with validation
    - Validation raises `ConfigurationError` with field name for missing required fields (source_path, target_path, join_key)
    - _Requirements: 8.1, 8.2, 8.3_
  - [x] 1.3 Write property test for configuration validation
    - **Property 13: Invalid configuration raises descriptive error**
    - **Validates: Requirements 8.3**

- [x] 2. Implement Normalizer component
  - [x] 2.1 Implement Normalizer class in `normalizer.py`
    - Implement `rename_columns_to_snake_case()` converting PascalCase to snake_case
    - Implement `lowercase_uuids()` converting UUID values to lowercase
    - Implement `coalesce_nulls()` converting "NULL" strings, empty strings, and whitespace-only to NaN
    - Implement `normalize()` orchestrator that applies enabled rules
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_
  - [x] 2.2 Write property test for PascalCase to snake_case normalization
    - **Property 2: PascalCase to snake_case normalization**
    - **Validates: Requirements 2.1**
  - [x] 2.3 Write property test for UUID lowercase normalization
    - **Property 3: UUID lowercase normalization**
    - **Validates: Requirements 2.2**
  - [x] 2.4 Write property test for NULL coalescing normalization
    - **Property 4: NULL coalescing normalization**
    - **Validates: Requirements 2.3, 2.4, 2.5, 2.6**
  - [x] 2.5 Write property test for non-null non-UUID value preservation
    - **Property 5: Non-null non-UUID value preservation**
    - **Validates: Requirements 2.6**

- [x] 3. Implement Schema Comparator
  - [x] 3.1 Implement SchemaComparator class and SchemaResult dataclass in `schema_comparator.py`
    - Implement `compare()` method that detects matched, missing, extra columns and naming mismatches
    - Use column_mapping to resolve PascalCase/snake_case equivalences
    - _Requirements: 1.1, 1.2, 1.3, 1.4_
  - [x] 3.2 Write property test for schema comparison partitioning
    - **Property 1: Schema comparison partitions all columns**
    - **Validates: Requirements 1.1, 1.2, 1.3, 1.4**

- [x] 4. Implement Data Comparator
  - [x] 4.1 Implement DataComparator class with row classification in `data_comparator.py`
    - Implement `classify_rows()` using join key to partition into missing, orphaned, matched sets
    - Implement soft delete handling: classify soft-deleted absent rows as exclusions, soft-deleted present rows as unexpected
    - Implement `compare_fields()` for field-level diff on matched rows
    - Implement `run()` orchestrator combining schema result with row and field comparison
    - _Requirements: 3.1, 3.2, 3.3, 4.1, 4.2, 4.3, 5.1, 5.2, 5.3_
  - [x] 4.2 Write property test for row classification completeness
    - **Property 6: Row classification is a complete partition**
    - **Validates: Requirements 3.1, 3.2, 3.3**
  - [x] 4.3 Write property test for field mismatch detection
    - **Property 7: Field mismatch detection completeness**
    - **Validates: Requirements 4.1, 4.2**
  - [x] 4.4 Write property test for soft delete classification
    - **Property 8: Soft delete classification correctness**
    - **Validates: Requirements 5.1, 5.2, 5.3**

- [x] 5. Checkpoint - Core comparison logic
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Implement Reporter
  - [x] 6.1 Implement Reporter class with Discrepancy, FixRecommendation, and DiscrepancyReport dataclasses in `reporter.py`
    - Implement `build_report()` converting ComparisonResult into structured DiscrepancyReport with root cause annotations
    - Implement `to_markdown()` rendering report as Markdown
    - Implement `to_json()` rendering report as JSON
    - Implement `generate_fix_recommendations()` producing fix recommendations with authoritative system, action, and downstream impacts
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 7.1, 7.2, 7.3_
  - [x] 6.2 Write property test for report summary count invariant
    - **Property 9: Report summary counts match actual discrepancy counts**
    - **Validates: Requirements 6.2**
  - [x] 6.3 Write property test for root cause completeness
    - **Property 10: Report completeness — every discrepancy has a root cause**
    - **Validates: Requirements 6.1, 6.3**
  - [x] 6.4 Write property test for report serialization round trip
    - **Property 11: Report serialization round trip**
    - **Validates: Requirements 6.4**
  - [x] 6.5 Write property test for fix recommendation completeness
    - **Property 12: Fix recommendation completeness**
    - **Validates: Requirements 7.1, 7.2, 7.3**

- [x] 7. Implement Loader and chunked processing
  - [x] 7.1 Implement Loader class in `loader.py`
    - Implement `load_full()` for small datasets
    - Implement `load()` with chunked reading via `pd.read_csv(chunksize=N)`
    - Handle file-not-found, encoding errors, and corrupted CSV mid-stream
    - _Requirements: 9.1, 9.2, 9.3, 9.5_
  - [x] 7.2 Implement ReconciliationEngine orchestrator in `engine.py`
    - Implement `run()` for full in-memory processing
    - Implement `run_chunked()` for chunk-based processing
    - Wire together Loader, Normalizer, SchemaComparator, DataComparator, and Reporter
    - _Requirements: 8.1, 8.2, 8.4, 9.1, 9.4_
  - [x] 7.3 Write property test for chunked processing equivalence
    - **Property 14: Chunked processing equivalence**
    - **Validates: Requirements 9.1**

- [x] 8. Implement CLI entry point (`reconcile.py`)
  - [x] 8.1 Create `reconcile.py` as the main entry point
    - Accept command-line arguments for source path, target path, join key, chunk size, output format
    - Build ReconciliationConfig from arguments
    - Run the engine and write output files (discrepancy_report.md, fixes.md)
    - _Requirements: 8.1, 6.4, 7.1, 7.2, 7.3_

- [x] 9. Checkpoint - Full pipeline integration
  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. Generate documentation deliverables
  - [x] 10.1 Run reconcile.py against provided sample data and generate `discrepancy_report.md`
    - Execute the engine against `data/dbo_workers.csv` and `data/gold_workers.csv`
    - Write the Markdown discrepancy report covering all 8 known discrepancies
    - _Requirements: 6.1, 6.2, 6.3_
  - [x] 10.2 Generate `fixes.md` from the discrepancy report
    - Document fix recommendations for each discrepancy: authoritative system, change needed, downstream impacts
    - _Requirements: 7.1, 7.2, 7.3_
  - [x] 10.3 Write `pipeline.md` — automated monitoring pipeline proposal
    - Define scheduled cadence, alerting thresholds, historical tracking, orchestration integration points
    - Include Mermaid diagram of the monitoring pipeline
    - _Requirements: 10.1, 10.2, 10.3, 10.4_
  - [x] 10.4 Write `flow.md` — Mermaid flow diagram of the Python implementation
    - Document the reconciliation pipeline stages with white text, gray/black shapes
    - _Requirements: 11.2_
  - [x] 10.5 Write `README.md` — GitHub-ready project readme
    - Include setup instructions, usage examples, project structure, configuration reference
    - _Requirements: 11.1_
  - [x] 10.6 Create `prompts.md` — interaction log template
    - Set up the prompts.md file with timestamp logging format
    - _Requirements: 11.3_

- [x] 11. Write integration tests against sample data
  - [x] 11.1 Write integration test verifying all 8 known discrepancies are detected
    - Run full pipeline against dbo_workers.csv and gold_workers.csv
    - Assert all 8 known discrepancies (schema naming, missing DeletedAt, UUID casing, row 1003 soft delete, row 1006 orphan, row 1008 missing, worker 1007 name mismatch, NULL handling) are present in the report
    - _Requirements: 1.1, 1.2, 2.2, 3.1, 3.2, 4.1, 5.1_

- [x] 12. Final checkpoint - All tests pass and deliverables complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 13. Add validation dataclasses and config extensions
  - [x] 13.1 Add UUIDValidationFailure, ValidationResult dataclasses and FieldValidationRule to config
    - Add `UUIDValidationFailure` dataclass to `reconcile/data_comparator.py` with fields: row_id, column, value, reason
    - Add `ValidationResult` dataclass to `reconcile/data_comparator.py` with fields: uuid_failures, intra_null_inconsistencies, pattern_violations
    - Add `FieldValidationRule` dataclass to `reconcile/config.py` with fields: column, type, pattern
    - Add `field_validation_rules` field to `ReconciliationConfig`
    - Add `validation_result` field to `ComparisonResult`
    - _Requirements: 12.1, 12.4, 13.3, 15.5_

- [x] 14. Implement UUID format validation
  - [x] 14.1 Add `validate_uuids` method to Normalizer
    - Implement UUID validation using regex `^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`
    - Return list of `UUIDValidationFailure` for non-conforming values
    - Include row_id (join key), column name, invalid value, and reason (non_hex_characters, invalid_length, invalid_format)
    - _Requirements: 12.1, 12.2, 12.3_
  - [x]* 14.2 Write property test for UUID format validation
    - **Property 15: UUID format validation**
    - **Validates: Requirements 12.1, 12.2, 12.3**
  - [x]* 14.3 Write unit tests for UUID validation with known invalid UUIDs
    - Test with `c9d8e7f6-abcd-1234-5678-mnop12345678` (non-hex chars)
    - Test with truncated UUIDs, extra characters, missing hyphens
    - _Requirements: 12.2, 12.3_

- [x] 15. Implement intra-dataset NULL consistency detection
  - [x] 15.1 Add `detect_intra_null_inconsistency` method to Normalizer
    - Scan each column for multiple NULL representations (empty string, "NULL" string, whitespace-only)
    - Return list of dicts with dataset name, field name, distinct representations, and row identifiers per representation
    - Check both source and target independently
    - _Requirements: 13.1, 13.2, 13.4_
  - [x]* 15.2 Write property test for intra-NULL consistency detection
    - **Property 16: Intra-dataset NULL consistency detection**
    - **Validates: Requirements 13.1, 13.2, 13.4**
  - [x]* 15.3 Write unit tests for intra-NULL detection with sample data
    - Test with crew_id having "NULL" (row 1003) and empty string (row 1005) in source
    - Test with dataset having consistent NULL representation (no flag expected)
    - _Requirements: 13.1, 13.2_

- [x] 16. Implement enhanced soft delete recommendations
  - [x] 16.1 Update Reporter to produce smarter soft-delete recommendations
    - When soft-delete column is missing from target schema AND is the configured soft_delete_column, recommend flag/archive mechanism instead of "Add column"
    - When a row is a soft-deleted exclusion, recommend three options: flag as deleted, explicitly exclude, or archive — instead of "No action needed"
    - _Requirements: 14.1, 14.2, 14.3, 14.4_
  - [x]* 16.2 Write property test for soft delete recommendation content
    - **Property 17: Soft delete recommendations contain actionable options**
    - **Validates: Requirements 14.3, 14.4**
  - [x]* 16.3 Write unit tests for enhanced soft delete recommendations
    - Verify soft-delete column missing recommendation mentions flag/archive
    - Verify soft-deleted exclusion recommendation contains all three options
    - _Requirements: 14.1, 14.2, 14.3_

- [x] 17. Implement data type and pattern validation
  - [x] 17.1 Add `validate_patterns` method to Normalizer
    - Validate date fields for consistent format within column
    - Validate numeric fields contain only numeric content
    - Validate fields against configured regex patterns
    - Return list of violation dicts with row_id, column, value, expected_pattern
    - _Requirements: 15.2, 15.3, 15.4, 15.5_
  - [x]* 17.2 Write property test for pattern validation
    - **Property 18: Data type and pattern validation**
    - **Validates: Requirements 15.2, 15.3, 15.4, 15.5**
  - [x]* 17.3 Write unit tests for pattern validation
    - Test date format consistency detection
    - Test numeric validation with non-numeric values
    - Test worker_code pattern "W-\\d{3}" against sample data
    - _Requirements: 15.2, 15.3, 15.4_

- [x] 18. Checkpoint - New validation logic complete
  - Ensure all tests pass, ask the user if questions arise.

- [x] 19. Wire validation into engine and reporter
  - [x] 19.1 Update ReconciliationEngine to run validation checks
    - Call `validate_uuids` on raw data before normalization for UUID columns
    - Call `detect_intra_null_inconsistency` on raw source and target data
    - Call `validate_patterns` for configured field validation rules
    - Attach `ValidationResult` to `ComparisonResult`
    - _Requirements: 12.4, 13.3, 15.5_
  - [x] 19.2 Update Reporter to emit new discrepancy categories
    - Emit "invalid_uuid" discrepancies (severity: critical) from ValidationResult.uuid_failures
    - Emit "intra_null_inconsistency" discrepancies (severity: warning) from ValidationResult.intra_null_inconsistencies
    - Emit "pattern_violation" discrepancies (severity: warning) from ValidationResult.pattern_violations
    - _Requirements: 12.4, 13.3, 15.5_

- [x] 20. Update integration tests for new discrepancies
  - [x] 20.1 Update integration test to verify new discrepancies from sample data
    - Verify invalid UUID `c9d8e7f6-abcd-1234-5678-mnop12345678` in target is flagged
    - Verify intra-NULL inconsistency for crew_id in source (empty string vs "NULL" string)
    - Verify enhanced soft-delete recommendations contain flag/exclude/archive options
    - Update total discrepancy count assertion
    - _Requirements: 12.4, 13.3, 14.3, 14.4_

- [x] 21. Regenerate reports with new findings
  - [x] 21.1 Re-run reconcile.py and update discrepancy_report.md and fixes.md
    - Execute engine with updated config including field_validation_rules
    - Regenerate discrepancy_report.md with new validation findings
    - Regenerate fixes.md with enhanced recommendations
    - _Requirements: 6.1, 7.1, 12.4, 13.3, 14.3, 15.5_

- [x] 22. Final checkpoint - All new and existing tests pass
  - Ensure all 161+ existing tests still pass plus new tests, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Property tests use Hypothesis with minimum 100 iterations per property
- Checkpoints at tasks 5, 9, 12, 18, and 22 ensure incremental validation
- The 18 correctness properties from the design document are distributed across tasks 1–17
- Documentation deliverables (task 10) are generated after the core engine is validated
- Tasks 1–12 are completed from the original implementation (161 tests passing)
- Tasks 13–22 implement the 5 new gaps: UUID validation, intra-NULL consistency, enhanced soft delete recommendations, and pattern validation
- Existing tests must not break — new tasks extend the existing codebase
