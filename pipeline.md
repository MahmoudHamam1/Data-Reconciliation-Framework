# Automated Monitoring Pipeline Proposal

This document defines an automated monitoring pipeline for the Data Reconciliation Framework. The pipeline ensures ongoing data consistency between the SQL Server source system and the Databricks Gold layer, detecting drift before it impacts downstream dashboards.

## Scheduled Execution Cadence

| Schedule | Trigger | Scope | Purpose |
|----------|---------|-------|---------|
| Daily (post-ETL) | Triggered after ETL job completion | Full reconciliation | Catch discrepancies introduced by the latest data load |
| Hourly (business hours) | Cron: `0 * 8-18 * * MON-FRI` | Schema-only check | Detect structural changes quickly |
| Weekly (Sunday 02:00 UTC) | Cron: `0 2 * * SUN` | Full reconciliation + trend report | Generate weekly trend summary for stakeholders |
| On-demand | Manual trigger or API call | Configurable scope | Ad-hoc investigation after incidents |

The daily post-ETL run is the primary schedule. It should be configured as a downstream dependency of the ETL pipeline so it executes only after data loading completes successfully. The cadence is configurable via the `RECONCILE_SCHEDULE` environment variable or orchestrator configuration.

## Alerting Thresholds

Alerts are tiered by severity to avoid notification fatigue while ensuring critical issues get immediate attention.

| Condition | Severity | Action |
|-----------|----------|--------|
| Any `critical` discrepancy (missing rows, orphaned rows, missing schema columns) | Critical | Immediate alert via PagerDuty / Slack `#data-alerts` channel |
| > 5 `warning` discrepancies (field mismatches, extra columns) | Warning | Daily digest email to data engineering team |
| > 0 `info` discrepancies (naming conventions, NULL handling, soft-delete exclusions) | Info | Logged to dashboard; included in weekly trend report |
| Reconciliation job failure (crash, timeout, file not found) | Critical | Immediate alert with error details and last successful run timestamp |
| No discrepancies detected | OK | Silent; logged to historical tracking store |

Thresholds are configurable via a `monitoring_config.yaml`:

```yaml
alerting:
  critical:
    trigger: "count > 0"
    channels: ["pagerduty", "slack:#data-alerts"]
  warning:
    trigger: "count > 5"
    channels: ["email:data-team@company.com"]
    frequency: "daily_digest"
  info:
    trigger: "count > 0"
    channels: ["dashboard"]
    frequency: "weekly_summary"
  job_failure:
    channels: ["pagerduty", "slack:#data-alerts"]
```

## Historical Tracking

Reconciliation results are stored for trend analysis and regression detection.

### Storage Schema

Each reconciliation run produces a record stored in a tracking table (or JSON Lines file for simpler deployments):

```sql
CREATE TABLE reconciliation_history (
    run_id          VARCHAR(36) PRIMARY KEY,  -- UUID
    run_timestamp   TIMESTAMP NOT NULL,
    source_path     VARCHAR(500),
    target_path     VARCHAR(500),
    schedule_type   VARCHAR(20),              -- 'daily', 'hourly', 'weekly', 'on_demand'
    status          VARCHAR(10),              -- 'success', 'failure'
    critical_count  INT DEFAULT 0,
    warning_count   INT DEFAULT 0,
    info_count      INT DEFAULT 0,
    total_source_rows INT,
    total_target_rows INT,
    duration_seconds  FLOAT,
    report_json     TEXT,                     -- Full JSON report for drill-down
    error_message   TEXT                      -- NULL on success
);
```

### Trend Analysis Queries

Track discrepancy trends over time to detect regressions or confirm fixes:

```sql
-- Weekly trend: critical discrepancies over the last 8 weeks
SELECT
    DATE_TRUNC('week', run_timestamp) AS week,
    AVG(critical_count) AS avg_critical,
    MAX(critical_count) AS max_critical,
    COUNT(*) AS runs
FROM reconciliation_history
WHERE run_timestamp >= CURRENT_DATE - INTERVAL '8 weeks'
  AND schedule_type = 'daily'
GROUP BY DATE_TRUNC('week', run_timestamp)
ORDER BY week;
```

### File-Based Alternative

For environments without a database, results are appended to a JSON Lines file (`reconciliation_history.jsonl`):

```json
{"run_id": "a1b2c3d4", "run_timestamp": "2025-01-15T06:30:00Z", "status": "success", "critical_count": 0, "warning_count": 2, "info_count": 5}
{"run_id": "e5f6g7h8", "run_timestamp": "2025-01-16T06:30:00Z", "status": "success", "critical_count": 1, "warning_count": 1, "info_count": 5}
```

## Orchestration Integration Points

### Apache Airflow

The reconciliation pipeline integrates as a downstream task in an existing Airflow DAG:

```python
from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.operators.bash import BashOperator
from airflow.utils.dates import days_ago
from datetime import timedelta

default_args = {
    "owner": "data-engineering",
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    dag_id="data_reconciliation_pipeline",
    default_args=default_args,
    schedule_interval=None,  # Triggered by ETL DAG
    start_date=days_ago(1),
    catchup=False,
    tags=["reconciliation", "data-quality"],
) as dag:

    run_reconciliation = BashOperator(
        task_id="run_reconciliation",
        bash_command=(
            "python reconcile.py "
            "--source data/dbo_workers.csv "
            "--target data/gold_workers.csv "
            "--join-key worker_id "
            "--output both"
        ),
    )

    check_critical = PythonOperator(
        task_id="check_critical_discrepancies",
        python_callable=lambda: __import__("json").load(
            open("discrepancy_report.json")
        )["summary"].get("missing_row", 0)
        + __import__("json").load(open("discrepancy_report.json"))["summary"].get(
            "orphaned_row", 0
        )
        == 0,
    )

    notify_on_failure = BashOperator(
        task_id="notify_on_failure",
        bash_command='echo "Critical discrepancies detected" | slack-notify',
        trigger_rule="one_failed",
    )

    store_results = PythonOperator(
        task_id="store_history",
        python_callable=lambda: print("Store results to reconciliation_history"),
    )

    run_reconciliation >> check_critical >> [notify_on_failure, store_results]
```

### Databricks Workflows

For Databricks-native environments, the reconciliation runs as a notebook task within a Databricks Workflow:

```json
{
  "name": "data-reconciliation-workflow",
  "tasks": [
    {
      "task_key": "run_reconciliation",
      "notebook_task": {
        "notebook_path": "/Repos/data-engineering/reconciliation/reconcile_notebook",
        "base_parameters": {
          "source_path": "/mnt/data/dbo_workers.csv",
          "target_path": "/mnt/gold/gold_workers.csv",
          "join_key": "worker_id",
          "output_format": "both"
        }
      },
      "cluster_id": "existing-cluster-id"
    },
    {
      "task_key": "check_and_alert",
      "depends_on": [{"task_key": "run_reconciliation"}],
      "notebook_task": {
        "notebook_path": "/Repos/data-engineering/reconciliation/alert_notebook"
      }
    },
    {
      "task_key": "store_history",
      "depends_on": [{"task_key": "run_reconciliation"}],
      "notebook_task": {
        "notebook_path": "/Repos/data-engineering/reconciliation/store_history_notebook"
      }
    }
  ],
  "schedule": {
    "quartz_cron_expression": "0 30 6 * * ?",
    "timezone_id": "UTC"
  }
}
```

## Monitoring Pipeline Diagram

```mermaid
graph TD
    style ETL fill:#333,stroke:#666,color:#fff
    style TRIGGER fill:#333,stroke:#666,color:#fff
    style LOAD fill:#444,stroke:#777,color:#fff
    style NORMALIZE fill:#444,stroke:#777,color:#fff
    style COMPARE fill:#444,stroke:#777,color:#fff
    style REPORT fill:#444,stroke:#777,color:#fff
    style STORE fill:#555,stroke:#888,color:#fff
    style EVALUATE fill:#555,stroke:#888,color:#fff
    style ALERT_CRIT fill:#800,stroke:#a00,color:#fff
    style ALERT_WARN fill:#860,stroke:#a80,color:#fff
    style DASHBOARD fill:#555,stroke:#888,color:#fff
    style TREND fill:#555,stroke:#888,color:#fff
    style OK fill:#060,stroke:#080,color:#fff

    ETL[ETL Job Completes] --> TRIGGER[Trigger Reconciliation]
    TRIGGER --> LOAD[Load Source & Target Data]
    LOAD --> NORMALIZE[Normalize Both Datasets]
    NORMALIZE --> COMPARE[Schema + Data Comparison]
    COMPARE --> REPORT[Generate Discrepancy Report]
    REPORT --> STORE[Store Results in History]
    REPORT --> EVALUATE{Evaluate Thresholds}

    EVALUATE -->|Critical > 0| ALERT_CRIT[Immediate Alert: PagerDuty + Slack]
    EVALUATE -->|Warnings > 5| ALERT_WARN[Daily Digest: Email]
    EVALUATE -->|Info only| DASHBOARD[Log to Dashboard]
    EVALUATE -->|No discrepancies| OK[Silent OK — Logged]

    STORE --> TREND[Weekly Trend Analysis]
    TREND --> DASHBOARD
```

## Summary

| Requirement | Coverage |
|-------------|----------|
| 10.1 — Scheduled execution cadence | Daily post-ETL, hourly schema checks, weekly trend reports, on-demand |
| 10.2 — Alerting thresholds | Tiered: critical (immediate), warning (daily digest), info (dashboard) |
| 10.3 — Historical tracking | SQL table or JSON Lines file with per-run metrics and full report storage |
| 10.4 — Orchestration integration | Airflow DAG example and Databricks Workflow example with task dependencies |
