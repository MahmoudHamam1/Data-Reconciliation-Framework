# Product Overview

Data Reconciliation Framework — a Python CLI tool that compares datasets between a SQL Server source system and a Databricks Gold layer target.

## What It Does

Detects discrepancies between source and target CSV datasets across multiple dimensions:
- Schema differences (missing/extra columns, naming convention mismatches)
- Row-level issues (missing rows, orphaned rows, soft-delete handling)
- Field-level mismatches (value differences between matched rows)
- Data quality issues (invalid UUIDs, inconsistent NULL representations, pattern violations)

Produces structured discrepancy reports (Markdown + JSON) with root cause annotations and fix recommendations.

## Pipeline

Five-stage linear pipeline: **Load → Normalize → Validate → Compare → Report**

The engine orchestrates the full flow. It supports both in-memory (`run()`) and chunked (`run_chunked()`) execution for large datasets.

## Domain Context

- Source system uses PascalCase columns (e.g., `WorkerID`, `ProjectID`)
- Target system uses snake_case columns (e.g., `worker_id`, `project_id`)
- Soft deletes are tracked via a `DeletedAt` column in source
- UUIDs may differ in casing between systems
- NULL values may be represented as `"NULL"` strings, empty strings, or whitespace in source
