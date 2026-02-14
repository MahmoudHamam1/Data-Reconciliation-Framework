# Discrepancy Report

**Run timestamp:** 2026-02-14T14:56:25.726589
**Source:** data/dbo_workers.csv
**Target:** data/gold_workers.csv

## Summary

| Category | Count |
|----------|-------|
| field_mismatch | 1 |
| intra_null_inconsistency | 1 |
| invalid_uuid | 1 |
| missing_row | 1 |
| null_handling | 1 |
| orphaned_row | 1 |
| schema_missing_column | 1 |
| schema_naming_mismatch | 1 |
| soft_deleted_exclusion | 1 |
| uuid_casing | 1 |

## Schema Differences

- **[CRITICAL]** Column 'deleted_at' exists in source but not in target
  - Root cause: Column exists in source but not in target
- **[INFO]** Schema naming convention differs: source uses PascalCase, target uses snake_case (9 columns affected: 'WorkerID' → 'worker_id', 'ProjectID' → 'project_id', 'WorkerCode' → 'worker_code', 'WorkerName' → 'worker_name', 'TradeID' → 'trade_id', 'CrewID' → 'crew_id', 'Status' → 'status', 'HireDate' → 'hire_date', 'CreatedAt' → 'created_at')
  - Root cause: PascalCase vs snake_case naming convention difference between source and target systems

## Normalization Differences

- **[INFO]** UUID casing differs for column 'project_id': source uses UPPERCASE, target uses lowercase
  - Root cause: UUID casing convention differs between source (UPPERCASE) and target (lowercase)
- **[INFO]** NULL handling differs for field 'crew_id' on worker_id=1003: source='NULL' vs target is empty/NULL
  - Root cause: NULL representation differs between systems (string 'NULL' vs empty/NaN)

## Row Differences

- **[CRITICAL]** Row with worker_id=1008 present in source but missing from target
  - Root cause: Row present in source but missing from target
- **[CRITICAL]** Row with worker_id=1006 present in target but not in source
  - Root cause: Row present in target but not in source
- **[INFO]** Row with worker_id=1003 is soft-deleted in source and correctly excluded from target
  - Root cause: Soft-deleted in source, correctly excluded from target

## Field Mismatches

- **[WARNING]** Field 'worker_name' differs for worker_id=1007: source='Fatima Al-Rashid' vs target='Fatima Rashid'
  - Root cause: Field value differs between source and target

## Validation Findings

- **[CRITICAL]** Invalid UUID in column 'project_id' for worker_id=1006: 'c9d8e7f6-abcd-1234-5678-mnop12345678' (non_hex_characters)
  - Root cause: UUID value contains non hex characters
- **[WARNING]** Inconsistent NULL representations in source field 'crew_id': 'NULL_string' (1 rows), 'empty_string' (1 rows)
  - Root cause: Multiple NULL representations coexist in the same column within the source dataset

## Fix Recommendations

1. **Column 'deleted_at' exists in source but not in target**
   - Authoritative system: source
   - Action: Column 'deleted_at' is the soft-delete indicator — exclusion from the target mapping is expected. Recommend adding a boolean 'is_deleted' flag in the target, or archiving soft-deleted records to a separate table, rather than replicating the raw timestamp column
   - Downstream impacts: Soft-deleted records may need a flag or archive mechanism in the target for auditability, Downstream reports should filter on the flag to exclude logically deleted records
2. **Schema naming convention differs: source uses PascalCase, target uses snake_case (9 columns affected: 'WorkerID' → 'worker_id', 'ProjectID' → 'project_id', 'WorkerCode' → 'worker_code', 'WorkerName' → 'worker_name', 'TradeID' → 'trade_id', 'CrewID' → 'crew_id', 'Status' → 'status', 'HireDate' → 'hire_date', 'CreatedAt' → 'created_at')**
   - Authoritative system: target
   - Action: Apply snake_case column mapping in the ETL pipeline for all source columns
   - Downstream impacts: Column references in reporting queries must use the mapped names
3. **UUID casing differs for column 'project_id': source uses UPPERCASE, target uses lowercase**
   - Authoritative system: target
   - Action: Normalize UUID casing for column 'project_id' to lowercase in the ETL pipeline
   - Downstream impacts: JOIN operations on UUID columns may fail if casing is not normalized, String comparisons on UUIDs will produce false mismatches without normalization
4. **NULL handling differs for field 'crew_id' on worker_id=1003: source='NULL' vs target is empty/NULL**
   - Authoritative system: target
   - Action: Standardize NULL representation for field 'crew_id' in the ETL pipeline to use consistent NULL handling
   - Downstream impacts: Queries filtering on NULL values may return different results across systems, Aggregation functions (COUNT, SUM) may handle NULLs differently
5. **Row with worker_id=1008 present in source but missing from target**
   - Authoritative system: source
   - Action: Insert row worker_id=1008 into the target system
   - Downstream impacts: Dashboards will undercount records, Aggregations and KPIs may be inaccurate
6. **Row with worker_id=1006 present in target but not in source**
   - Authoritative system: source
   - Action: Remove row worker_id=1006 from the target system or investigate its origin
   - Downstream impacts: Dashboards may show phantom records, Join operations with related tables may produce unexpected results
7. **Row with worker_id=1003 is soft-deleted in source and correctly excluded from target**
   - Authoritative system: source
   - Action: Row worker_id=1003 is soft-deleted in source. Options: (1) Flag the record as deleted in the target with an 'is_deleted' column, (2) Explicitly exclude the record from target pipelines, (3) Archive the record to a separate historical table
   - Downstream impacts: Flagging preserves audit trail while filtering from active queries, Exclusion keeps the target clean but loses historical context, Archiving provides full history without cluttering the active dataset
8. **Field 'worker_name' differs for worker_id=1007: source='Fatima Al-Rashid' vs target='Fatima Rashid'**
   - Authoritative system: source
   - Action: Update field 'worker_name' for worker_id=1007 in target to match source value 'Fatima Al-Rashid'
   - Downstream impacts: Reports filtering or grouping by 'worker_name' may show different results, Calculated columns depending on this field may need recalculation
9. **Invalid UUID in column 'project_id' for worker_id=1006: 'c9d8e7f6-abcd-1234-5678-mnop12345678' (non_hex_characters)**
   - Authoritative system: source
   - Action: Fix invalid UUID 'c9d8e7f6-abcd-1234-5678-mnop12345678' in column 'project_id' for worker_id=1006
   - Downstream impacts: JOIN operations on this UUID column will fail or produce incorrect matches, Data integrity constraints may be violated
10. **Inconsistent NULL representations in source field 'crew_id': 'NULL_string' (1 rows), 'empty_string' (1 rows)**
   - Authoritative system: source
   - Action: Standardize NULL representation in source field 'crew_id' to use a single convention (empty string or database NULL)
   - Downstream impacts: Inconsistent NULLs cause unreliable filtering and aggregation, ETL pipelines may handle different representations differently
