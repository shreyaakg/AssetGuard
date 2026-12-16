import json
import math
from functools import lru_cache

from flask import current_app

from app.models.asset import AssetType


_DEFAULT_RANGES = {
    AssetType.CHILLER: {
        "temperature": (-20, 120), "vibration": (0, 50), "pressure": (0, 3000),
        "current": (0, 1000), "power_consumption": (0, 5000), "operating_hours": (0, 1_000_000),
    },
    AssetType.PUMP: {
        "temperature": (-20, 120), "vibration": (0, 50), "pressure": (0, 5000),
        "current": (0, 1000), "power_consumption": (0, 5000), "operating_hours": (0, 1_000_000),
    },
    AssetType.GENERATOR: {
        "temperature": (-20, 160), "vibration": (0, 50), "pressure": (0, 3000),
        "current": (0, 3000), "power_consumption": (0, 10000), "operating_hours": (0, 1_000_000),
    },
    AssetType.AHU: {
        "temperature": (-20, 80), "vibration": (0, 30), "pressure": (0, 500),
        "current": (0, 500), "power_consumption": (0, 3000), "operating_hours": (0, 1_000_000),
    },
    AssetType.ELEVATOR: {
        "temperature": (-20, 100), "vibration": (0, 30), "pressure": (0, 1000),
        "current": (0, 2000), "power_consumption": (0, 5000), "operating_hours": (0, 1_000_000),
    },
}


@lru_cache(maxsize=8)
def _configured_overrides(raw_overrides: str) -> dict:
    if not raw_overrides:
        return {}
    try:
        overrides = json.loads(raw_overrides)
    except json.JSONDecodeError as exc:
        raise RuntimeError("SENSOR_RANGES_JSON must contain valid JSON.") from exc
    if not isinstance(overrides, dict):
        raise RuntimeError("SENSOR_RANGES_JSON must be an object keyed by asset type.")

    for asset_type, type_overrides in overrides.items():
        if asset_type not in _DEFAULT_RANGES or not isinstance(type_overrides, dict):
            raise RuntimeError(
                f"SENSOR_RANGES_JSON contains an unsupported asset type: {asset_type!r}."
            )
        for field, raw_range in type_overrides.items():
            if field not in _DEFAULT_RANGES[asset_type] or not isinstance(raw_range, list) or len(raw_range) != 2:
                raise RuntimeError(
                    f"Invalid sensor range override for {asset_type}.{field}."
                )
            try:
                minimum, maximum = map(float, raw_range)
            except (TypeError, ValueError, OverflowError) as exc:
                raise RuntimeError(
                    f"Invalid sensor range override for {asset_type}.{field}."
                ) from exc
            if not math.isfinite(minimum) or not math.isfinite(maximum) or minimum > maximum:
                raise RuntimeError(
                    f"Invalid sensor range override for {asset_type}.{field}."
                )
            type_overrides[field] = (minimum, maximum)
    return overrides


def validate_sensor_ranges_configuration(raw_overrides: str):
    _configured_overrides((raw_overrides or "").strip())


def sensor_ranges(asset_type: str) -> dict[str, tuple[float, float]]:
    if asset_type not in _DEFAULT_RANGES:
        raise ValueError(f"Unsupported asset type: {asset_type}")

    ranges = dict(_DEFAULT_RANGES[asset_type])
    raw_overrides = current_app.config.get("SENSOR_RANGES_JSON", "").strip()
    overrides = _configured_overrides(raw_overrides).get(asset_type, {})
    ranges.update(overrides)
    return ranges
