from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(__file__).resolve().parent
EC2_CATALOG_PATH = CONFIG_DIR / "ec2_catalog.json"
LLM_PRICING_PATH = CONFIG_DIR / "llm_pricing.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_ec2_catalog(path: Path = EC2_CATALOG_PATH) -> dict[str, Any]:
    data = _read_json(path)
    instances = data.get("instances", {})
    if not instances:
        raise ValueError("ec2_catalog.json has no instances defined.")

    for name, spec in instances.items():
        if spec["hourly_usd"] <= 0 or spec["vcpu"] <= 0 or spec["memory_gib"] <= 0:
            raise ValueError(f"Invalid positive numeric spec for EC2 '{name}'.")
        for ref_key in ("downsize_target", "memory_optimized_target", "graviton_target"):
            target = spec.get(ref_key)
            if target is not None and target not in instances:
                raise ValueError(
                    f"EC2 '{name}' {ref_key}='{target}' is missing from instances."
                )
    return data


def load_llm_pricing(
    as_of: date | None = None,
    path: Path = LLM_PRICING_PATH,
) -> dict[str, Any]:
    data = _read_json(path)
    models = data.get("models", {})
    if not models:
        raise ValueError("llm_pricing.json has no models defined.")

    effective_models: dict[str, dict[str, Any]] = {}
    for model_id, raw_spec in models.items():
        spec = dict(raw_spec)
        if spec["input_per_mtok"] < 0 or spec["output_per_mtok"] < 0:
            raise ValueError(f"Negative token price for model '{model_id}'.")

        target = spec.get("downgrade_target")
        if target is not None and target not in models:
            raise ValueError(
                f"Model '{model_id}' downgrade_target='{target}' is missing from models."
            )

        pending = spec.get("pending_rate_change")
        if as_of and pending and pending.get("effective_date"):
            if as_of >= date.fromisoformat(pending["effective_date"]):
                for field, value in pending.items():
                    if field != "effective_date":
                        spec[field] = value

        effective_models[model_id] = spec

    return {"metadata": data.get("metadata", {}), "models": effective_models}


def get_ec2_dim_rows() -> list[dict[str, Any]]:
    """Flat dimension rows ready for Spark createDataFrame + broadcast()."""
    catalog = load_ec2_catalog()
    rows = []
    for instance_type, spec in catalog["instances"].items():
        rows.append({"instance_type": instance_type, **spec})
    return rows


def get_llm_dim_rows(as_of: date | None = None) -> list[dict[str, Any]]:
    """Flat dimension rows ready for Spark createDataFrame + broadcast()."""
    catalog = load_llm_pricing(as_of=as_of)
    rows = []
    for model_id, spec in catalog["models"].items():
        row = {k: v for k, v in spec.items() if k != "pending_rate_change"}
        row["model"] = model_id
        rows.append(row)
    return rows