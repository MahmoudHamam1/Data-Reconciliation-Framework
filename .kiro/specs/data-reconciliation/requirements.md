# Requirements Document

## Introduction

This feature delivers a reusable data warehouse reconciliation framework for validating data consistency between a SQL Server source system and a Databricks Gold layer target. The framework detects schema differences, data mismatches, missing/orphaned rows, and normalization issues (UUID casing, NULL handling, soft deletes). It produces structured discrepancy reports, fix recommendations, and supports automated monitoring to prevent future drift. The primary motivation is resolving Power BI dashboard discrepancies caused by the SQL Server to Databricks migration.

## Glossary

- **Source_System**: The SQL Server database (dbo_workers table) treated as the source of truth
- **Target_System**: The Databricks Gold layer (gold_workers table) that should mirror the Source_System
- **Reconciliation_Engine**: The Python application that loads, normalizes, compares, and diffs datasets from Source_System and Target_System
- **Schema_Comparator**: The component that detects structural differences between Source_System and Target_System column definitions
- **Data_Comparator**: The component that detects row-level and field-level value differences between normalized datasets
- **Normalizer**: The component that transforms column names, UUID casing, and NULL representations into a canonical form before comparison
- **Discrepancy_Report**: A structured output documenting all schema and data differences found by the Reconciliation_Engine
- **Fix_Recommendation**: A documented recommendation specifying which system holds the correct value, what change is needed, and downstream impacts
- **Monitoring_Pipeline**: An automated process that periodically runs the Reconciliation_Engine and alerts on new discrepancies
- **Soft_Delete**: A record marked with a non-null DeletedAt timestamp in the Source_System, indicating logical deletion without physical removal
- **Orphaned_Row**: A row present in the Target_System that has no corresponding row in the Source_System
- **Missing_Row**: A row present in the Source_System that has no corresponding row in the Target_System
- **Canonical_Form**: The standardized representation used for comparison: snake_case column names, lowercase UUIDs, Python None for all NULL variants
- **UUID_Validator**: The component that checks UUID values conform to the 8-4-4-4-12 hexadecimal format and flags invalid entries
- **Pattern_Validator**: The component that validates field values against configured data type and pattern rules (UUID format, date format, numeric content, regex patterns)
- **Intra_NULL_Inconsistency**: A data quality issue where the same field within a single dataset uses multiple representations for missing values (e.g., empty string and "NULL" string)

## Requirements

### Requirement 1: Schema Comparison

**User Story:** As a data engineer, I want to compare the schema of the Source_System and Target_System, so that I can identify structural differences that cause data inconsistencies.

#### Acceptance Criteria

1. WHEN the Reconciliation_Engine loads column definitions from both systems, THE Schema_Comparator SHALL detect column naming convention differences (e.g., PascalCase vs snake_case) and report each mapping
2. WHEN the Source_System contains columns not present in the Target_System, THE Schema_Comparator SHALL report each missing column with its source name and data type
3. WHEN the Target_System contains columns not present in the Source_System, THE Schema_Comparator SHALL report each extra column with its target name and data type
4. WHEN schema differences are detected, THE Schema_Comparator SHALL produce a structured result containing the list of matched columns, missing columns, extra columns, and naming convention mismatches

### Requirement 2: Data Normalization

**User Story:** As a data engineer, I want the Reconciliation_Engine to normalize data from both systems into a canonical form, so that superficial formatting differences do not produce false-positive discrepancies.

#### Acceptance Criteria

1. WHEN loading Source_System data with PascalCase column names, THE Normalizer SHALL convert all column names to snake_case
2. WHEN loading data containing UUID values, THE Normalizer SHALL convert all UUIDs to lowercase
3. WHEN loading data containing the string literal "NULL", THE Normalizer SHALL convert the string "NULL" to Python None
4. WHEN loading data containing empty string values in nullable fields, THE Normalizer SHALL convert empty strings to Python None
5. WHEN loading data containing whitespace-only string values in nullable fields, THE Normalizer SHALL convert whitespace-only strings to Python None
6. THE Normalizer SHALL preserve non-null, non-empty, non-UUID values without modification during normalization

### Requirement 3: Row-Level Comparison

**User Story:** As a data engineer, I want to identify rows that are missing, orphaned, or matched between the two systems, so that I can understand the completeness of the migration.

#### Acceptance Criteria

1. WHEN a row exists in the Source_System but not in the Target_System, THE Data_Comparator SHALL classify the row as a Missing_Row and include the worker_id and all source field values in the result
2. WHEN a row exists in the Target_System but not in the Source_System, THE Data_Comparator SHALL classify the row as an Orphaned_Row and include the worker_id and all target field values in the result
3. WHEN a row exists in both systems, THE Data_Comparator SHALL classify the row as matched and include it in the set of rows for field-level comparison
4. THE Data_Comparator SHALL use the worker_id column as the join key for matching rows between systems

### Requirement 4: Field-Level Comparison

**User Story:** As a data engineer, I want to compare individual field values for matched rows, so that I can identify specific data mismatches and their locations.

#### Acceptance Criteria

1. WHEN two matched rows have differing values for a field after normalization, THE Data_Comparator SHALL report the worker_id, field name, source value, and target value for each mismatch
2. WHEN two matched rows have identical values for all compared fields after normalization, THE Data_Comparator SHALL classify the row as fully consistent
3. THE Data_Comparator SHALL compare only columns that exist in both systems after schema mapping

### Requirement 5: Soft Delete Handling

**User Story:** As a data engineer, I want the Reconciliation_Engine to account for soft-deleted records in the Source_System, so that missing rows in the Target_System can be correctly attributed to soft deletes rather than migration failures.

#### Acceptance Criteria

1. WHEN a Source_System row has a non-null DeletedAt value and is absent from the Target_System, THE Reconciliation_Engine SHALL classify the row as a soft-deleted exclusion rather than a Missing_Row
2. WHEN a Source_System row has a non-null DeletedAt value and is present in the Target_System, THE Reconciliation_Engine SHALL flag the row as an unexpected inclusion of a soft-deleted record
3. WHEN a Source_System row has a null DeletedAt value and is absent from the Target_System, THE Reconciliation_Engine SHALL classify the row as a genuine Missing_Row

### Requirement 6: Discrepancy Report Generation

**User Story:** As a data engineer, I want a comprehensive discrepancy report, so that I can communicate all differences to stakeholders and prioritize fixes.

#### Acceptance Criteria

1. WHEN the Reconciliation_Engine completes a comparison run, THE Reconciliation_Engine SHALL produce a Discrepancy_Report containing schema differences, missing rows, orphaned rows, field-level mismatches, and soft-delete classifications
2. WHEN generating the Discrepancy_Report, THE Reconciliation_Engine SHALL include a summary section with counts of each discrepancy type
3. WHEN generating the Discrepancy_Report, THE Reconciliation_Engine SHALL include root cause annotations for each discrepancy (e.g., "soft delete not migrated", "UUID casing difference", "name mismatch")
4. THE Reconciliation_Engine SHALL output the Discrepancy_Report in both structured data (Python dict/JSON) and Markdown formats

### Requirement 7: Fix Recommendation Generation

**User Story:** As a data engineer, I want fix recommendations for each discrepancy, so that I know which system holds the correct value, what changes are needed, and what downstream impacts to expect.

#### Acceptance Criteria

1. WHEN a discrepancy is identified, THE Reconciliation_Engine SHALL generate a Fix_Recommendation specifying which system holds the authoritative value
2. WHEN generating a Fix_Recommendation, THE Reconciliation_Engine SHALL describe the specific change needed to resolve the discrepancy
3. WHEN generating a Fix_Recommendation, THE Reconciliation_Engine SHALL list potential downstream impacts on related tables, calculated columns, and reporting dashboards

### Requirement 8: Reusable Framework Design

**User Story:** As a data engineer, I want the reconciliation tool to be reusable across different table pairs and data sources, so that I can apply it to future migrations without rewriting the logic.

#### Acceptance Criteria

1. THE Reconciliation_Engine SHALL accept configurable parameters for source file path, target file path, join key column name, and column mapping overrides
2. THE Reconciliation_Engine SHALL accept a configurable list of normalization rules to apply (UUID lowering, NULL coalescing, column renaming)
3. IF a required configuration parameter is missing, THEN THE Reconciliation_Engine SHALL raise a descriptive error identifying the missing parameter
4. THE Reconciliation_Engine SHALL separate data loading, normalization, comparison, and reporting into distinct composable components

### Requirement 9: Large Dataset Handling

**User Story:** As a data engineer, I want the Reconciliation_Engine to handle large datasets efficiently, so that reconciliation runs complete in reasonable time and without exhausting memory on production-scale tables.

#### Acceptance Criteria

1. THE Reconciliation_Engine SHALL process datasets using chunked or streaming reads to avoid loading entire files into memory at once
2. WHEN processing datasets exceeding available memory, THE Reconciliation_Engine SHALL use chunk-based comparison that processes a configurable number of rows per batch
3. THE Reconciliation_Engine SHALL support configurable chunk size with a sensible default (e.g., 10,000 rows)
4. WHEN processing large datasets, THE Reconciliation_Engine SHALL accumulate discrepancy results incrementally rather than holding all source and target data in memory simultaneously
5. IF a data file cannot be read or is corrupted mid-stream, THEN THE Reconciliation_Engine SHALL report the error with the chunk offset and continue processing remaining chunks

### Requirement 10: Monitoring Pipeline Specification

**User Story:** As a data engineer, I want an automated monitoring pipeline proposal, so that future data drift between Source_System and Target_System is detected before it impacts dashboards.

#### Acceptance Criteria

1. THE Monitoring_Pipeline specification SHALL define a scheduled execution cadence for the Reconciliation_Engine
2. THE Monitoring_Pipeline specification SHALL define alerting thresholds for discrepancy counts that trigger notifications
3. THE Monitoring_Pipeline specification SHALL define a historical tracking mechanism for discrepancy trends over time
4. THE Monitoring_Pipeline specification SHALL describe integration points with existing orchestration tools (e.g., Airflow, Databricks Workflows)

### Requirement 11: Documentation and Deliverables

**User Story:** As a data engineer, I want GitHub-ready documentation including a README, flow diagrams, and interaction logs, so that the project is maintainable and shareable.

#### Acceptance Criteria

1. THE Reconciliation_Engine project SHALL include a README.md with setup instructions, usage examples, project structure, and configuration reference
2. THE Reconciliation_Engine project SHALL include a Mermaid flow diagram documenting the Python implementation pipeline (white text, gray/black shapes)
3. THE Reconciliation_Engine project SHALL include a prompts.md file for logging user/assistant interactions with timestamps
4. WHEN a major design decision is made, THE documentation SHALL list three alternatives considered and the rationale for rejection

### Requirement 12: UUID Format Validation

**User Story:** As a data engineer, I want the Reconciliation_Engine to validate UUID format consistency, so that invalid or malformed UUIDs are flagged before they cause silent data corruption in joins and lookups.

#### Acceptance Criteria

1. WHEN a column is configured as a UUID column, THE Normalizer SHALL validate that each non-null value matches the 8-4-4-4-12 hexadecimal pattern (e.g., `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx` where each `x` is a valid hex character 0-9, a-f)
2. WHEN a UUID value contains non-hexadecimal characters (e.g., `mnop` in a UUID segment), THE Normalizer SHALL flag the value as an invalid UUID and include the worker_id, column name, and invalid value in a validation result
3. WHEN a UUID value does not have the expected length of 36 characters (including hyphens), THE Normalizer SHALL flag the value as a malformed UUID
4. WHEN UUID validation issues are detected, THE Reconciliation_Engine SHALL include the validation failures in the Discrepancy_Report with category "invalid_uuid" and severity "critical"

### Requirement 13: Intra-Dataset NULL Consistency

**User Story:** As a data engineer, I want the Reconciliation_Engine to detect inconsistent NULL representations within a single dataset, so that I can identify systemic data quality issues before cross-system comparison.

#### Acceptance Criteria

1. WHEN the same field within a single dataset uses multiple NULL representations (e.g., empty string for one row and the string "NULL" for another row), THE Reconciliation_Engine SHALL detect and flag the inconsistency
2. WHEN intra-dataset NULL inconsistency is detected, THE Reconciliation_Engine SHALL report the field name, the distinct NULL representations found, and the row identifiers (join key values) exhibiting each representation
3. WHEN intra-dataset NULL inconsistency is detected, THE Discrepancy_Report SHALL include the finding with category "intra_null_inconsistency" and severity "warning"
4. THE Reconciliation_Engine SHALL check for intra-dataset NULL consistency in both the Source_System and Target_System independently

### Requirement 14: Enhanced Soft Delete Recommendations

**User Story:** As a data engineer, I want smarter fix recommendations for soft-delete-related discrepancies, so that the data team receives actionable options instead of generic advice.

#### Acceptance Criteria

1. WHEN the soft-delete column (e.g., deleted_at) is missing from the Target_System schema, THE Reporter SHALL recommend adding a flag or archive mechanism for soft-deleted records rather than recommending adding the raw column
2. WHEN a soft-delete column is identified as the configured Soft_Delete column and is missing from the target, THE Reporter SHALL note that exclusion from the target mapping is expected behavior and recommend flagging or archiving the associated records
3. WHEN a row is classified as a soft-deleted exclusion, THE Reporter SHALL recommend one of: flag the record as deleted in the target, explicitly exclude the record from target pipelines, or archive the record — instead of "No action needed"
4. WHEN generating fix recommendations for soft-delete discrepancies, THE Reporter SHALL include all three options (flag, exclude, archive) so the data team can choose the appropriate approach

### Requirement 15: Data Type and Pattern Validation

**User Story:** As a data engineer, I want the Reconciliation_Engine to validate that field values conform to expected data types and patterns, so that format inconsistencies and type mismatches are caught early.

#### Acceptance Criteria

1. WHEN a column is configured as a UUID column, THE Reconciliation_Engine SHALL validate that all non-null values conform to the UUID format (covered by Requirement 12)
2. WHEN a column is configured as a date field, THE Reconciliation_Engine SHALL validate that all non-null values have a consistent date format within the column
3. WHEN a column is configured as numeric, THE Reconciliation_Engine SHALL validate that all non-null values contain only numeric content (digits, optional decimal point, optional leading minus sign)
4. WHEN a column has a configured pattern (e.g., worker_code follows "W-NNN"), THE Reconciliation_Engine SHALL validate that all non-null values match the specified regex pattern
5. WHEN pattern or type validation failures are detected, THE Reconciliation_Engine SHALL include the failures in the Discrepancy_Report with category "pattern_violation" and severity "warning", including the worker_id, column name, invalid value, and expected pattern
