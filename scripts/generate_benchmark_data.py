from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.loader import load_ec2_catalog, load_llm_pricing


CUR_HEADERS = [
    "source_system", "account_id", "usage_hour", "resource_id", "service",
    "region", "instance_type", "usage_type", "usage_quantity",
    "billed_cost", "effective_cost", "currency", "pricing_term",
    "environment", "role", "runtime", "workload_type",
    "ebs_gp3_gb", "public_ipv4_count", "application",
]

TELEMETRY_HEADERS = [
    "source_system", "account_id", "event_timestamp", "resource_id",
    "cpu_utilization", "memory_utilization", "network_mb_per_hr",
    "ebs_throughput_mbps", "avg_latency_ms", "error_count",
]

AI_HEADERS = [
    "source_system", "account_id", "event_timestamp", "request_id",
    "application", "prompt_version", "provider", "model", "task_type",
    "service_tier", "data_residency", "compliance_pinned",
    "latency_sla_minutes", "has_deterministic_verifier",
    "input_tokens", "output_tokens", "prefix_tokens",
    "cache_write_tokens", "cache_read_tokens", "cache_ttl_minutes",
    "prefix_hash", "prefix_has_dynamic_header", "prompt_hash",
    "max_tokens_configured", "external_tool_fee_usd",
    "latency_ms", "retry_count", "http_status", "outcome",
    "billed_cost", "effective_cost",
]


def _iso_utc(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


def _compute_llm_cost(
    spec: dict[str, Any],
    input_tokens: int,
    output_tokens: int,
    cache_write_tokens: int,
    cache_read_tokens: int,
    cache_ttl_minutes: int | None,
    service_tier: str,
    data_residency: str,
    external_tool_fee_usd: float,
) -> float:
    threshold = spec.get("long_context_threshold_tokens")
    in_mult = spec["long_context_input_mult"] if (threshold and input_tokens > threshold) else 1.0
    out_mult = spec["long_context_output_mult"] if (threshold and input_tokens > threshold) else 1.0
    res_mult = spec["residency_pin_mult"] if data_residency != "global" else 1.0

    is_batch = service_tier == "batch"
    batch_mult = spec["batch_multiplier"] if is_batch else 1.0

    write_mult = 1.0
    if cache_write_tokens > 0:
        long_ttl = spec.get("cache_write_long_ttl_min")
        if long_ttl and cache_ttl_minutes and cache_ttl_minutes >= long_ttl:
            write_mult = spec["cache_write_long_mult"]
        else:
            write_mult = spec["cache_write_short_mult"]

    read_mult = spec["cache_read_mult"]
    if is_batch and not spec["batch_cache_stacking"]:
        effective_read_mult = spec.get("batch_cache_read_mult") or read_mult
        read_cost = cache_read_tokens * spec["input_per_mtok"] * in_mult * effective_read_mult / 1_000_000
    else:
        read_cost = cache_read_tokens * spec["input_per_mtok"] * in_mult * read_mult * batch_mult / 1_000_000

    uncached_in = max(0, input_tokens - cache_write_tokens - cache_read_tokens)
    in_cost = uncached_in * spec["input_per_mtok"] * in_mult * batch_mult / 1_000_000
    write_cost = cache_write_tokens * spec["input_per_mtok"] * in_mult * write_mult * batch_mult / 1_000_000
    out_cost = output_tokens * spec["output_per_mtok"] * out_mult * batch_mult / 1_000_000

    return round((in_cost + write_cost + read_cost + out_cost) * res_mult + external_tool_fee_usd, 8)


def _ec2_profiles() -> list[dict[str, Any]]:
    return [
        # 1. Idle zombie dev box
        {
            "resource_id": "ec2-zombie-dev-01", "instance_type": "m5.xlarge",
            "environment": "dev", "role": "app", "runtime": "python",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 100, "public_ipv4_count": 1, "application": "sandbox-api",
            "scenario": "idle_zombie",
        },
        # 2. TRAP: Protected bastion host (low CPU/net, MUST NOT terminate)
        {
            "resource_id": "ec2-trap-bastion-02", "instance_type": "m5.large",
            "environment": "prod", "role": "bastion", "runtime": "legacy_x86",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 30, "public_ipv4_count": 1, "application": "platform-access",
            "scenario": "trap_protected_role",
        },
        # 3. Dev box busy Mon-Fri 09-19 UTC, idle off-hours
        {
            "resource_id": "ec2-sched-dev-03", "instance_type": "m5.2xlarge",
            "environment": "dev", "role": "app", "runtime": "python",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 200, "public_ipv4_count": 1, "application": "checkout-dev",
            "scenario": "schedule_only",
        },
        # 4. Waterfall combo: QA box idle off-hours AND overprovisioned during business hours
        {
            "resource_id": "ec2-waterfall-qa-04", "instance_type": "m5.2xlarge",
            "environment": "qa", "role": "app", "runtime": "python",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 100, "public_ipv4_count": 1, "application": "search-qa",
            "scenario": "waterfall_schedule_and_rightsize",
        },
        # 5. Clean prod rightsize candidate (m5.2xlarge -> m5.xlarge)
        {
            "resource_id": "ec2-rightsize-prod-05", "instance_type": "m5.2xlarge",
            "environment": "prod", "role": "app", "runtime": "java",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 120, "public_ipv4_count": 0, "application": "orders-api",
            "scenario": "rightsize_prod",
        },
        # 6. TRAP: Low avg CPU (~22%), high P99.5 RAM (~82%) -> MUST NOT downsize
        {
            "resource_id": "ec2-trap-ram-06", "instance_type": "m5.xlarge",
            "environment": "prod", "role": "app", "runtime": "java",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 100, "public_ipv4_count": 0, "application": "cache-worker",
            "scenario": "trap_high_memory",
        },
        # 7. TRAP: Low CPU, missing memory_utilization -> MUST emit enable_cw_agent
        {
            "resource_id": "ec2-trap-noram-07", "instance_type": "m5.xlarge",
            "environment": "prod", "role": "app", "runtime": "node",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 80, "public_ipv4_count": 0, "application": "legacy-portal",
            "scenario": "trap_missing_memory",
        },
        # 8. TRAP: Overprovisioned BUT 100% RI covered -> commitment headroom ($0 cash saving)
        {
            "resource_id": "ec2-trap-ri-08", "instance_type": "m5.xlarge",
            "environment": "prod", "role": "app", "runtime": "go",
            "workload_type": "web", "pricing_term": "ri",
            "ebs_gp3_gb": 100, "public_ipv4_count": 0, "application": "billing-core",
            "scenario": "trap_ri_covered",
        },
        # 9. TRAP: Low avg/P95 CPU, sharp P99.5 spike (88% in 1.1% of hours) -> MUST NOT downsize
        {
            "resource_id": "ec2-trap-spike-09", "instance_type": "m5.2xlarge",
            "environment": "prod", "role": "app", "runtime": "java",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 100, "public_ipv4_count": 0, "application": "ledger-sync",
            "scenario": "trap_p995_spike",
        },
        # 10. TRAP: Only 10 days of telemetry (<80% coverage) -> insufficient_data
        {
            "resource_id": "ec2-trap-lowcov-10", "instance_type": "m5.xlarge",
            "environment": "prod", "role": "app", "runtime": "python",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 80, "public_ipv4_count": 0, "application": "analytics-beta",
            "scenario": "trap_low_coverage",
        },
        # 11. Properly sized x86 prod with portable Python runtime -> Graviton4
        {
            "resource_id": "ec2-graviton-prod-11", "instance_type": "m5.xlarge",
            "environment": "prod", "role": "app", "runtime": "python",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 100, "public_ipv4_count": 0, "application": "feed-api",
            "scenario": "graviton_candidate",
        },
        # 12. Batch workload -> Spot eligible
        {
            "resource_id": "ec2-spot-batch-12", "instance_type": "c5.xlarge",
            "environment": "prod", "role": "app", "runtime": "go",
            "workload_type": "batch", "pricing_term": "on_demand",
            "ebs_gp3_gb": 50, "public_ipv4_count": 0, "application": "etl-runner",
            "scenario": "spot_candidate",
        },
        # 13. TRAP: Low CPU/RAM, EBS throughput P99 > 70% of m5.large baseline (455 Mbps)
        {
            "resource_id": "ec2-trap-netcap-13", "instance_type": "m5.xlarge",
            "environment": "prod", "role": "app", "runtime": "go",
            "workload_type": "web", "pricing_term": "on_demand",
            "ebs_gp3_gb": 500, "public_ipv4_count": 0, "application": "media-ingest",
            "scenario": "trap_ebs_cap",
        },
        # 14. Healthy control (Savings Plan, legacy x86, steady 60% util)
        {
            "resource_id": "ec2-healthy-prod-14", "instance_type": "m5.xlarge",
            "environment": "prod", "role": "app", "runtime": "legacy_x86",
            "workload_type": "web", "pricing_term": "savings_plan",
            "ebs_gp3_gb": 100, "public_ipv4_count": 0, "application": "erp-gateway",
            "scenario": "healthy_control",
        },
    ]


def _sample_telemetry(
    rng: random.Random, scenario: str, ts: datetime, hour_idx: int, total_hours: int
) -> dict[str, Any] | None:
    is_business_hr = (ts.weekday() < 5) and (9 <= ts.hour < 19)

    cpu: float
    mem: float | None
    net_mb = round(rng.uniform(25.0, 120.0), 2)
    ebs_mbps = round(rng.uniform(15.0, 90.0), 2)
    latency = round(rng.uniform(60.0, 140.0), 2)
    errors = rng.choice([0, 0, 0, 1])

    if scenario == "idle_zombie":
        cpu = rng.uniform(0.3, 1.8)
        mem = rng.uniform(8.0, 18.0)
        net_mb = rng.uniform(0.01, 0.12)      # < 5 MB/day
        ebs_mbps = rng.uniform(0.1, 1.0)
        latency = rng.uniform(20.0, 60.0)
        errors = 0
    elif scenario == "trap_protected_role":
        cpu = rng.uniform(0.5, 2.2)
        mem = rng.uniform(10.0, 18.0)
        net_mb = rng.uniform(0.02, 0.15)
        ebs_mbps = rng.uniform(0.1, 1.0)
        errors = 0
    elif scenario == "schedule_only":
        if is_business_hr:
            cpu, mem = rng.uniform(48.0, 64.0), rng.uniform(45.0, 58.0)
        else:
            cpu, mem = rng.uniform(0.4, 1.6), rng.uniform(14.0, 22.0)
            net_mb = rng.uniform(0.1, 0.8)
    elif scenario == "waterfall_schedule_and_rightsize":
        if is_business_hr:
            cpu, mem = rng.uniform(14.0, 21.0), rng.uniform(18.0, 25.0)
        else:
            cpu, mem = rng.uniform(0.3, 1.3), rng.uniform(10.0, 16.0)
            net_mb = rng.uniform(0.05, 0.4)
    elif scenario == "rightsize_prod":
        cpu, mem = rng.uniform(12.0, 21.0), rng.uniform(16.0, 26.0)
    elif scenario == "trap_high_memory":
        cpu, mem = rng.uniform(16.0, 28.0), rng.uniform(76.0, 84.0)
    elif scenario == "trap_missing_memory":
        cpu, mem = rng.uniform(10.0, 18.0), None
    elif scenario == "trap_ri_covered":
        cpu, mem = rng.uniform(11.0, 19.0), rng.uniform(15.0, 24.0)
    elif scenario == "trap_p995_spike":
        # 8+ spike hours (~1.1% of 720h) so P95 looks calm (~22%) while P99.5 hits ~88%
        if hour_idx % 90 == 12:
            cpu, mem = rng.uniform(86.0, 92.0), rng.uniform(35.0, 44.0)
        else:
            cpu, mem = rng.uniform(14.0, 23.0), rng.uniform(18.0, 26.0)
    elif scenario == "trap_low_coverage":
        # Emit only the first 10 days (240h out of 720h = 33% coverage)
        if hour_idx >= 240:
            return None
        cpu, mem = rng.uniform(11.0, 18.0), rng.uniform(16.0, 24.0)
    elif scenario == "graviton_candidate":
        cpu, mem = rng.uniform(48.0, 62.0), rng.uniform(52.0, 65.0)
    elif scenario == "spot_candidate":
        cpu, mem = rng.uniform(58.0, 74.0), rng.uniform(44.0, 58.0)
    elif scenario == "trap_ebs_cap":
        cpu, mem = rng.uniform(12.0, 18.0), rng.uniform(16.0, 24.0)
        ebs_mbps = rng.uniform(490.0, 560.0)  # > 70% of m5.large's 650 Mbps baseline
    else:  # healthy_control
        cpu, mem = rng.uniform(54.0, 68.0), rng.uniform(55.0, 68.0)

    return {
        "cpu_utilization": round(cpu, 2),
        "memory_utilization": "" if mem is None else round(mem, 2),
        "network_mb_per_hr": round(net_mb, 3),
        "ebs_throughput_mbps": round(ebs_mbps, 2),
        "avg_latency_ms": latency,
        "error_count": errors,
    }


def _generate_infra(
    rng: random.Random,
    start_ts: datetime,
    days: int,
    scale: int,
    ec2_catalog: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    instances = ec2_catalog["instances"]
    overhead = ec2_catalog["fixed_overhead_assumptions"]
    profiles = list(_ec2_profiles())

    # Optional background healthy fleet for Spark scale benchmarks
    for i in range(max(0, (scale - 1) * 14)):
        itype = rng.choice(["m5.xlarge", "c5.xlarge", "m8g.xlarge", "t4g.large"])
        profiles.append({
            "resource_id": f"ec2-bg-{i:04d}", "instance_type": itype,
            "environment": rng.choice(["prod", "prod", "staging"]),
            "role": "app", "runtime": "legacy_x86", "workload_type": "web",
            "pricing_term": rng.choice(["on_demand", "savings_plan"]),
            "ebs_gp3_gb": 80, "public_ipv4_count": 0, "application": f"svc-{i % 10}",
            "scenario": "healthy_control",
        })

    cur_rows: list[dict[str, Any]] = []
    tel_rows: list[dict[str, Any]] = []
    total_hours = days * 24

    for p in profiles:
        spec = instances[p["instance_type"]]
        hourly_od = spec["hourly_usd"]
        ebs_hr = p["ebs_gp3_gb"] * overhead["ebs_gp3_usd_per_gb_month"] / 730.0
        ip_hr = p["public_ipv4_count"] * overhead["public_ipv4_usd_per_hour"]

        for h in range(total_hours):
            ts = start_ts + timedelta(hours=h)
            base_od_cost = hourly_od + ebs_hr + ip_hr

            if p["pricing_term"] == "ri":
                # ADR-1: Upfront commitment invoice spike on hour 0; amortized effective_cost hourly
                billed = (hourly_od * 0.65 * total_hours) + ebs_hr + ip_hr if h == 0 else (ebs_hr + ip_hr)
                effective = hourly_od * 0.65 + ebs_hr + ip_hr
            elif p["pricing_term"] == "savings_plan":
                billed = hourly_od * 0.70 + ebs_hr + ip_hr
                effective = billed
            else:
                billed = base_od_cost
                effective = base_od_cost

            cur_rows.append({
                "source_system": "aws_cur_v2",
                "account_id": "111122223333",
                "usage_hour": _iso_utc(ts),
                "resource_id": p["resource_id"],
                "service": "EC2",
                "region": ec2_catalog["metadata"]["region"],
                "instance_type": p["instance_type"],
                "usage_type": f"USW-BoxUsage:{p['instance_type']}",
                "usage_quantity": 1.0,
                "billed_cost": round(billed, 6),
                "effective_cost": round(effective, 6),
                "currency": "USD",
                "pricing_term": p["pricing_term"],
                "environment": p["environment"],
                "role": p["role"],
                "runtime": p["runtime"],
                "workload_type": p["workload_type"],
                "ebs_gp3_gb": p["ebs_gp3_gb"],
                "public_ipv4_count": p["public_ipv4_count"],
                "application": p["application"],
            })

            tel = _sample_telemetry(rng, p["scenario"], ts, h, total_hours)
            if tel is not None:
                tel_rows.append({
                    "source_system": "cloudwatch",
                    "account_id": "111122223333",
                    "event_timestamp": _iso_utc(ts + timedelta(minutes=2)),
                    "resource_id": p["resource_id"],
                    **tel,
                })

    return cur_rows, tel_rows


def _generate_ai(
    rng: random.Random,
    start_ts: datetime,
    days: int,
    scale: int,
    llm_models: dict[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    req_seq = 0

    def emit(
        ts: datetime, app: str, model: str, task_type: str,
        input_tokens: int, output_tokens: int, prefix_tokens: int = 0,
        cache_write_tokens: int = 0, cache_read_tokens: int = 0,
        cache_ttl_minutes: int | None = None,
        prefix_hash: str = "", prefix_has_dynamic_header: bool = False,
        prompt_hash: str = "", service_tier: str = "standard",
        data_residency: str = "global", compliance_pinned: bool = False,
        latency_sla_minutes: int = 5, has_verifier: bool = False,
        max_tokens_configured: bool = True, external_tool_fee: float = 0.0,
        latency_ms: float = 650.0, retry_count: int = 0,
        http_status: int = 200, outcome: str = "success",
        prompt_version: str = "v1.0",
    ) -> None:
        nonlocal req_seq
        req_seq += 1
        spec = llm_models[model]
        cost = _compute_llm_cost(
            spec, input_tokens, output_tokens, cache_write_tokens,
            cache_read_tokens, cache_ttl_minutes, service_tier,
            data_residency, external_tool_fee,
        )
        rows.append({
            "source_system": f"{spec['provider']}_gateway",
            "account_id": "111122223333",
            "event_timestamp": _iso_utc(ts),
            "request_id": f"req-{req_seq:07d}",
            "application": app,
            "prompt_version": prompt_version,
            "provider": spec["provider"],
            "model": model,
            "task_type": task_type,
            "service_tier": service_tier,
            "data_residency": data_residency,
            "compliance_pinned": str(compliance_pinned).lower(),
            "latency_sla_minutes": latency_sla_minutes,
            "has_deterministic_verifier": str(has_verifier).lower(),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "prefix_tokens": prefix_tokens,
            "cache_write_tokens": cache_write_tokens,
            "cache_read_tokens": cache_read_tokens,
            "cache_ttl_minutes": "" if cache_ttl_minutes is None else cache_ttl_minutes,
            "prefix_hash": prefix_hash,
            "prefix_has_dynamic_header": str(prefix_has_dynamic_header).lower(),
            "prompt_hash": prompt_hash,
            "max_tokens_configured": str(max_tokens_configured).lower(),
            "external_tool_fee_usd": round(external_tool_fee, 5),
            "latency_ms": round(latency_ms, 1),
            "retry_count": retry_count,
            "http_status": http_status,
            "outcome": outcome,
            "billed_cost": cost,
            "effective_cost": cost,
        })

    for d in range(days):
        day_ts = start_ts + timedelta(days=d)

        # 1. Loop / retry storm + tier-capped 429 (OpenAI)
        for rep in range(8 if d % 3 == 0 else 1):
            emit(
                day_ts + timedelta(hours=11, seconds=rep * 20),
                "app-support-bot", "gpt-6.2-sol", "chat",
                rng.randint(850, 950), rng.randint(150, 220),
                prompt_hash="loop-prompt-429" if d % 3 == 0 else f"chat-{d}",
                retry_count=rep if d % 3 == 0 else 0,
                http_status=429 if (d % 3 == 0 and rep >= 5) else 200,
                outcome="tier_capped" if (d % 3 == 0 and rep >= 5) else "success",
            )

        # 2. Cache-bust dynamic header (Anthropic)
        for i in range(6):
            emit(
                day_ts + timedelta(hours=10, minutes=i),
                "app-doc-qa", "claude-sonnet-5.6", "summarization",
                2900, 250, prefix_tokens=2500,
                prefix_hash="doc-qa-sys-v1", prefix_has_dynamic_header=True,
                prompt_hash=f"docqa-{d}-{i}",
            )

        # 3. Negative-ROI cache write waste: 1h TTL (2.0x write), zero reads (Anthropic)
        for i in range(4):
            emit(
                day_ts + timedelta(hours=13, minutes=i * 10),
                "app-contract-rev", "claude-opus-5.6", "reasoning",
                3600, 400, prefix_tokens=3000,
                cache_write_tokens=3000, cache_read_tokens=0, cache_ttl_minutes=60,
                prefix_hash=f"unique-contract-{d}-{i}",
                prompt_hash=f"contract-{d}-{i}",
            )

        # 4. Healthy prefix caching opportunity (Anthropic, static 2400-tok prefix, 6 calls / 5 min)
        for i in range(6):
            emit(
                day_ts + timedelta(hours=9, seconds=i * 45),
                "app-wiki-assistant", "claude-sonnet-5.6", "chat",
                2850, 180, prefix_tokens=2400,
                prefix_hash="wiki-static-v2", prefix_has_dynamic_header=False,
                prompt_hash=f"wiki-{d}-{i}",
            )

        # 5. Async Batch / Flex offload (Google Gemini 3.6 Flash)
        for i in range(5):
            emit(
                day_ts + timedelta(hours=2, minutes=i * 5),
                "app-nightly-evals", "gemini-3.6-flash", "eval",
                1400, 300, latency_sla_minutes=720, service_tier="standard",
                prompt_hash=f"eval-{d}-{i}",
            )

        # 6. Model routing / cascade candidate with deterministic verifier (OpenAI flagship)
        for i in range(8):
            emit(
                day_ts + timedelta(hours=15, minutes=i * 3),
                "app-invoice-extract", "gpt-6.2-astra", "extraction",
                rng.randint(450, 750), rng.randint(80, 140),
                has_verifier=True, prompt_hash=f"inv-{d}-{i}",
            )

        # 7. Long-context pricing cliff (>200K input tokens on Gemini 3.1 Pro Preview)
        for i in range(2):
            emit(
                day_ts + timedelta(hours=16, minutes=i * 15),
                "app-research-agent", "gemini-3.1-pro-preview", "reasoning",
                215000, 1200, external_tool_fee=0.035,
                prompt_hash=f"res-{d}-{i}",
            )

        # 8. Accidental US residency tax (1.1x without compliance_pinned)
        for i in range(5):
            emit(
                day_ts + timedelta(hours=12, minutes=i * 4),
                "app-residency-leak", "gpt-6.2-sol", "chat",
                900, 220, data_residency="us", compliance_pinned=False,
                prompt_hash=f"resleak-{d}-{i}",
            )

        # 9. Uncapped output bloat (output / input > 15x)
        for i in range(4):
            emit(
                day_ts + timedelta(hours=14, minutes=i * 5),
                "app-output-bloat", "claude-sonnet-5.6", "summarization",
                400, 6500, max_tokens_configured=False,
                prompt_hash=f"bloat-{d}-{i}",
            )

        # 10. MAD hourly token velocity anomaly (3-hour runaway spike on day index 24)
        for h in range(24):
            is_spike = (d == min(24, days - 1)) and (h in (14, 15, 16))
            count = 36 if is_spike else rng.randint(2, 4)
            for i in range(count):
                emit(
                    day_ts + timedelta(hours=h, seconds=i * 10),
                    "app-agent-spike", "gemini-4-hydrogen", "coding",
                    rng.randint(1800, 2400) if is_spike else rng.randint(800, 1200),
                    rng.randint(500, 700) if is_spike else rng.randint(200, 350),
                    prompt_hash=f"agent-{d}-{h}-{i}",
                )

        # 11. TRAP: Short prefix on Gemini 4 (1200 < 4096 min) -> MUST NOT recommend caching
        for i in range(5):
            emit(
                day_ts + timedelta(hours=17, seconds=i * 30),
                "app-trap-short-prefix", "gemini-4-carbon", "chat",
                1600, 200, prefix_tokens=1200,
                prefix_hash="gem4-short-prefix", prefix_has_dynamic_header=False,
                prompt_hash=f"shortp-{d}-{i}",
            )

        # 12. TRAP: Compliance-pinned US residency -> MUST NOT flag residency_pin_waste
        for i in range(4):
            emit(
                day_ts + timedelta(hours=18, minutes=i * 5),
                "app-trap-compliance", "claude-opus-5.6", "classification",
                700, 80, data_residency="us", compliance_pinned=True,
                prompt_hash=f"comp-{d}-{i}",
            )

        # 13. TRAP: Batch + cache non-stacking model (Gemini 3.1 Pro Preview)
        for i in range(4):
            emit(
                day_ts + timedelta(hours=3, minutes=i * 2),
                "app-trap-batch-nocache", "gemini-3.1-pro-preview", "summarization",
                7500, 400, prefix_tokens=6000,
                latency_sla_minutes=240, service_tier="standard",
                prefix_hash="gem31-static-6k", prefix_has_dynamic_header=False,
                prompt_hash=f"gem31-{d}-{i}",
            )

    # Extra background volume for scale benchmarking
    for _ in range(max(0, (scale - 1) * 2000)):
        d = rng.randrange(days)
        model = rng.choice(["gpt-6-luna", "claude-haiku-5.5", "gemini-3.5-flash-lite"])
        emit(
            start_ts + timedelta(days=d, minutes=rng.randrange(1440)),
            f"app-bg-{rng.randrange(5)}", model, "classification",
            rng.randint(200, 600), rng.randint(40, 120),
            prompt_hash=f"bg-{rng.randrange(10000)}",
        )

    return rows


def _inject_dirty_and_duplicates(
    cur_rows: list[dict[str, Any]],
    tel_rows: list[dict[str, Any]],
    ai_rows: list[dict[str, Any]],
) -> dict[str, int]:
    # 5 exact duplicate rows per dataset (must be deduped by idempotency_key)
    cur_rows.extend(dict(r) for r in cur_rows[:5])
    tel_rows.extend(dict(r) for r in tel_rows[:5])
    ai_rows.extend(dict(r) for r in ai_rows[:5])

    # 3 malformed rows per dataset (must land in silver_quarantine)
    cur_rows.extend([
        {**cur_rows[0], "billed_cost": -12.5, "effective_cost": -12.5, "resource_id": "bad-cur-neg"},
        {**cur_rows[0], "resource_id": ""},
        {**cur_rows[0], "usage_hour": "not-a-timestamp", "resource_id": "bad-cur-ts"},
    ])
    tel_rows.extend([
        {**tel_rows[0], "cpu_utilization": 145.0, "resource_id": "bad-tel-cpu-hi"},
        {**tel_rows[0], "cpu_utilization": -5.0, "resource_id": "bad-tel-cpu-lo"},
        {**tel_rows[0], "memory_utilization": 110.0, "resource_id": "bad-tel-mem-hi"},
    ])
    ai_rows.extend([
        {**ai_rows[0], "request_id": "bad-ai-neg-tok", "input_tokens": -100},
        {**ai_rows[0], "request_id": "bad-ai-no-model", "model": ""},
        {**ai_rows[0], "request_id": "bad-ai-neg-lat", "latency_ms": -25.0},
    ])

    return {
        "duplicates_injected_per_dataset": 5,
        "quarantine_rows_injected": {"cur": 3, "telemetry": 3, "ai_usage": 3},
    }


def _build_ground_truth(days: int, seed: int, scale: int, quality_counts: dict[str, Any]) -> dict[str, Any]:
    return {
        "metadata": {"days": days, "seed": seed, "scale": scale, "as_of": "2027-01-02"},
        "data_quality": quality_counts,
        "ec2": {
            "expected": {
                "ec2-zombie-dev-01": ["terminate_or_snapshot"],
                "ec2-sched-dev-03": ["schedule_stop_start"],
                "ec2-waterfall-qa-04": ["schedule_stop_start", "rightsize"],
                "ec2-rightsize-prod-05": ["rightsize"],
                "ec2-trap-noram-07": ["enable_cw_agent"],
                "ec2-trap-ri-08": ["frees_commitment_headroom"],
                "ec2-trap-lowcov-10": ["insufficient_data"],
                "ec2-graviton-prod-11": ["migrate_to_graviton4"],
                "ec2-spot-batch-12": ["migrate_to_spot"],
            },
            "forbidden_traps": {
                "ec2-trap-bastion-02": ["terminate_or_snapshot", "schedule_stop_start"],
                "ec2-trap-ram-06": ["rightsize", "memory_downsize_no_headroom"],
                "ec2-trap-noram-07": ["rightsize"],
                "ec2-trap-ri-08": ["rightsize_direct_cash"],
                "ec2-trap-spike-09": ["rightsize"],
                "ec2-trap-lowcov-10": ["rightsize", "terminate_or_snapshot"],
                "ec2-trap-netcap-13": ["rightsize"],
                "ec2-healthy-prod-14": ["terminate_or_snapshot", "schedule_stop_start", "rightsize", "migrate_to_graviton4", "migrate_to_spot"],
            },
        },
        "ai": {
            "expected": {
                "app-support-bot": ["eliminate_loop_waste"],
                "app-doc-qa": ["cache_bust_detected"],
                "app-contract-rev": ["cache_write_waste"],
                "app-wiki-assistant": ["enable_prefix_caching"],
                "app-nightly-evals": ["batch_or_flex_offload"],
                "app-invoice-extract": ["model_routing_opportunity"],
                "app-research-agent": ["context_cliff_warning"],
                "app-residency-leak": ["residency_pin_waste"],
                "app-output-bloat": ["output_bloat_warning"],
                "app-agent-spike": ["mad_velocity_anomaly"],
            },
            "forbidden_traps": {
                "app-trap-short-prefix": ["enable_prefix_caching"],
                "app-trap-compliance": ["residency_pin_waste"],
                "app-trap-batch-nocache": ["stack_batch_and_cache_95_pct"],
            },
        },
    }


def _write_csv(path: Path, headers: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic Cloud+AI FinOps benchmark dataset.")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--scale", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-dir", type=str, default="data/benchmark")
    args = parser.parse_args()

    out_dir = PROJECT_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(args.seed)
    ec2_catalog = load_ec2_catalog()
    llm_models = load_llm_pricing(as_of=date(2027, 1, 2))["models"]

    # 30-day window ending 2026-12-30T23:00:00Z (right before 2027-01-02)
    start_ts = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)

    cur_rows, tel_rows = _generate_infra(rng, start_ts, args.days, args.scale, ec2_catalog)
    ai_rows = _generate_ai(rng, start_ts, args.days, args.scale, llm_models)
    quality_counts = _inject_dirty_and_duplicates(cur_rows, tel_rows, ai_rows)

    _write_csv(out_dir / "cur_hourly.csv", CUR_HEADERS, cur_rows)
    _write_csv(out_dir / "telemetry_hourly.csv", TELEMETRY_HEADERS, tel_rows)
    _write_csv(out_dir / "ai_usage.csv", AI_HEADERS, ai_rows)

    truth = _build_ground_truth(args.days, args.seed, args.scale, quality_counts)
    (out_dir / "ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")

    print(
        f"Generated benchmark dataset in {out_dir}:\n"
        f"  cur_hourly.csv       : {len(cur_rows):,} rows\n"
        f"  telemetry_hourly.csv : {len(tel_rows):,} rows\n"
        f"  ai_usage.csv         : {len(ai_rows):,} rows\n"
        f"  ground_truth.json    : {len(truth['ec2']['expected']) + len(truth['ai']['expected'])} expected, "
        f"{len(truth['ec2']['forbidden_traps']) + len(truth['ai']['forbidden_traps'])} trap controls"
    )


if __name__ == "__main__":
    main()