from pyspark.sql import types as T

# Raw ingest schemas (read as strings first so bad rows go to quarantine, not crash Spark)
CUR_SILVER_SCHEMA = T.StructType([
    T.StructField("idempotency_key", T.StringType(), False),
    T.StructField("source_system", T.StringType(), False),
    T.StructField("account_id", T.StringType(), False),
    T.StructField("usage_hour", T.TimestampType(), False),
    T.StructField("resource_id", T.StringType(), False),
    T.StructField("service", T.StringType(), False),
    T.StructField("region", T.StringType(), True),
    T.StructField("instance_type", T.StringType(), True),
    T.StructField("usage_type", T.StringType(), False),
    T.StructField("usage_quantity", T.DoubleType(), True),
    T.StructField("billed_cost", T.DoubleType(), False),
    T.StructField("effective_cost", T.DoubleType(), False),
    T.StructField("currency", T.StringType(), False),
    T.StructField("pricing_term", T.StringType(), False),       # on_demand | ri | savings_plan | spot
    T.StructField("environment", T.StringType(), True),         # prod | dev | staging | qa
    T.StructField("role", T.StringType(), True),                # bastion | standby | nat | dns | app
    T.StructField("runtime", T.StringType(), True),             # python | node | java | go | legacy_x86
    T.StructField("workload_type", T.StringType(), True),       # web | db | batch | ci_runner | stateless_worker
    T.StructField("ebs_gp3_gb", T.DoubleType(), True),
    T.StructField("public_ipv4_count", T.IntegerType(), True),
    T.StructField("application", T.StringType(), True),
])

TELEMETRY_SILVER_SCHEMA = T.StructType([
    T.StructField("idempotency_key", T.StringType(), False),
    T.StructField("source_system", T.StringType(), False),
    T.StructField("account_id", T.StringType(), False),
    T.StructField("event_timestamp", T.TimestampType(), False),
    T.StructField("usage_hour", T.TimestampType(), False),
    T.StructField("resource_id", T.StringType(), False),
    T.StructField("cpu_utilization", T.DoubleType(), True),     # nullable allowed? Checked at rule layer
    T.StructField("memory_utilization", T.DoubleType(), True),  # NULL -> triggers enable_cw_agent
    T.StructField("network_mb_per_hr", T.DoubleType(), True),
    T.StructField("ebs_throughput_mbps", T.DoubleType(), True),
    T.StructField("avg_latency_ms", T.DoubleType(), True),
    T.StructField("error_count", T.DoubleType(), True),
])

AI_USAGE_SILVER_SCHEMA = T.StructType([
    T.StructField("idempotency_key", T.StringType(), False),
    T.StructField("source_system", T.StringType(), False),
    T.StructField("account_id", T.StringType(), False),
    T.StructField("event_timestamp", T.TimestampType(), False),
    T.StructField("usage_hour", T.TimestampType(), False),
    T.StructField("request_id", T.StringType(), False),
    T.StructField("application", T.StringType(), False),
    T.StructField("prompt_version", T.StringType(), True),
    T.StructField("provider", T.StringType(), False),           # openai | anthropic | google | ...
    T.StructField("model", T.StringType(), False),
    T.StructField("task_type", T.StringType(), False),          # classification | extraction | summarization | coding | reasoning | chat
    T.StructField("service_tier", T.StringType(), False),       # standard | batch | flex | fast
    T.StructField("data_residency", T.StringType(), False),     # global | us | eu
    T.StructField("compliance_pinned", T.BooleanType(), False),
    T.StructField("latency_sla_minutes", T.IntegerType(), True),
    T.StructField("has_deterministic_verifier", T.BooleanType(), False),
    T.StructField("input_tokens", T.LongType(), False),
    T.StructField("output_tokens", T.LongType(), False),
    T.StructField("prefix_tokens", T.LongType(), False),
    T.StructField("cache_write_tokens", T.LongType(), False),
    T.StructField("cache_read_tokens", T.LongType(), False),
    T.StructField("cache_ttl_minutes", T.IntegerType(), True),
    T.StructField("prefix_hash", T.StringType(), True),
    T.StructField("prefix_has_dynamic_header", T.BooleanType(), False),
    T.StructField("prompt_hash", T.StringType(), True),
    T.StructField("max_tokens_configured", T.BooleanType(), False),
    T.StructField("external_tool_fee_usd", T.DoubleType(), False),
    T.StructField("latency_ms", T.DoubleType(), False),
    T.StructField("retry_count", T.IntegerType(), False),
    T.StructField("http_status", T.IntegerType(), False),
    T.StructField("outcome", T.StringType(), False),            # success | failed | rate_limited | tier_capped
    T.StructField("billed_cost", T.DoubleType(), True),         # nullable if estimated from catalog
    T.StructField("effective_cost", T.DoubleType(), True),
])

QUARANTINE_SCHEMA = T.StructType([
    T.StructField("dataset_type", T.StringType(), False),
    T.StructField("source_file", T.StringType(), False),
    T.StructField("reason_code", T.StringType(), False),
    T.StructField("raw_payload", T.StringType(), False),
    T.StructField("quarantined_at", T.TimestampType(), False),
])

CANDIDATE_SCHEMA = T.StructType([
    T.StructField("recommendation_id", T.StringType(), False),
    T.StructField("rule_id", T.StringType(), False),
    T.StructField("rule_version", T.StringType(), False),
    T.StructField("category", T.StringType(), False),           # INFRASTRUCTURE | AI
    T.StructField("action_type", T.StringType(), False),
    T.StructField("target", T.StringType(), False),
    T.StructField("resource_id", T.StringType(), True),
    T.StructField("service", T.StringType(), True),
    T.StructField("provider", T.StringType(), True),
    T.StructField("title", T.StringType(), False),
    T.StructField("current_state", T.StringType(), False),
    T.StructField("proposed_action", T.StringType(), False),
    T.StructField("waterfall_step", T.IntegerType(), False),
    T.StructField("baseline_monthly_cost", T.DoubleType(), False),
    T.StructField("monthly_saving", T.DoubleType(), False),
    T.StructField("currency", T.StringType(), False),
    T.StructField("savings_type", T.StringType(), False),       # direct_cash | commitment_headroom | upper_bound_eval_required | risk_alert | observability_action
    T.StructField("performance_impact", T.StringType(), False), # LOW | MEDIUM | HIGH
    T.StructField("impact_note", T.StringType(), False),
    T.StructField("confidence", T.DoubleType(), False),
    T.StructField("rationale", T.StringType(), False),
    T.StructField("evidence", T.StringType(), False),           # JSON string
])