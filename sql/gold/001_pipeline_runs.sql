-- Written by the Python runner, never by dbt: a model rebuild must not erase the audit trail.
-- Timestamps are naive and hold UTC (docs/referencia/gold.md).
CREATE TABLE IF NOT EXISTS PIPELINE_RUNS (
    RUN_ID STRING,
    KIND STRING,
    FROM_DATE DATE,
    TO_DATE DATE,
    LAST_BUSINESS_DATE DATE,
    STARTED_AT TIMESTAMP_NTZ,
    FINISHED_AT TIMESTAMP_NTZ,
    STATUS STRING
);
