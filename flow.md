# Reconciliation Pipeline — Flow Diagram

```mermaid
flowchart TD
    classDef entryNode fill:#333,stroke:#666,color:#fff
    classDef configNode fill:#333,stroke:#666,color:#fff
    classDef loadNode fill:#555,stroke:#888,color:#fff
    classDef normNode fill:#555,stroke:#888,color:#fff
    classDef validateNode fill:#444,stroke:#777,color:#fff
    classDef schemaNode fill:#333,stroke:#666,color:#fff
    classDef dataNode fill:#333,stroke:#666,color:#fff
    classDef reportNode fill:#555,stroke:#888,color:#fff
    classDef outputNode fill:#333,stroke:#888,color:#fff
    classDef inputNode fill:#555,stroke:#888,color:#fff

    CLI["reconcile.py — CLI Entry"]:::entryNode
    CONFIG["ReconciliationConfig <br> parse args, validate paths,<br> build normalization rules"]:::configNode

    SRC[("Source CSV <br> dbo_workers.csv")]:::inputNode
    TGT[("Target CSV <br> gold_workers.csv")]:::inputNode

    LOADER{"Loader <br> full load or<br> chunked read"}:::loadNode

    VALIDATE["Validator<br> UUID format check (8-4-4-4-12 hex) <br> intra-NULL consistency <br> data type & pattern validation"]:::validateNode

    NORM["Normalizer<br> rename columns → snake_case <br> lowercase UUIDs <br> coalesce nulls"]:::normNode

    SCHEMA["SchemaComparator<br> matched · missing · extra columns <br> naming convention mismatches"]:::schemaNode

    DATA["DataComparator<br>row classification — missing · orphaned · matched<br>field-level comparison <br> soft delete handling"]:::dataNode

    REPORTER["Reporter<br>build_report · to_markdown<br>to_json · generate_fix_recommendations"]:::reportNode

    OUT_MD(["discrepancy_report.md"]):::outputNode
    OUT_JSON(["discrepancy_report.json"]):::outputNode
    OUT_FIX(["fixes.md"]):::outputNode

    CLI --> CONFIG
    CONFIG --> LOADER
    SRC --> LOADER
    TGT --> LOADER
    LOADER --> VALIDATE
    VALIDATE --> NORM
    NORM --> SCHEMA
    NORM --> DATA
    SCHEMA --> DATA
    DATA --> REPORTER
    VALIDATE --> REPORTER
    REPORTER --> OUT_MD
    REPORTER --> OUT_JSON
    REPORTER --> OUT_FIX
```
