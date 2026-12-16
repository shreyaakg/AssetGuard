"""Sensor data simulator — generates realistic readings per asset type and mode."""
import random
from datetime import datetime, timezone, timedelta
from app.models.sensor import Condition

# Each asset type defines (normal_range, warning_range, critical_range) per parameter.
# Range tuples are (min, max). None means the parameter is not applicable.
_PROFILES = {
    "Chiller": {
        "temperature":        ((6.0,  12.0),  (12.1, 18.0),  (18.1, 30.0)),
        "vibration":          ((0.1,  1.5),   (1.6,  3.0),   (3.1,  6.0)),
        "pressure":           ((400,  600),   (601,  750),   (751,  900)),
        "current":            ((20.0, 40.0),  (40.1, 55.0),  (55.1, 80.0)),
        "power_consumption":  ((15.0, 30.0),  (30.1, 45.0),  (45.1, 70.0)),
        "operating_hours":    ((0,    8760),  (0,    8760),  (0,    8760)),
    },
    "Pump": {
        "temperature":        ((20.0, 40.0),  (40.1, 55.0),  (55.1, 80.0)),
        "vibration":          ((0.05, 1.0),   (1.01, 2.5),   (2.51, 5.0)),
        "pressure":           ((100,  300),   (301,  450),   (451,  600)),
        "current":            ((5.0,  15.0),  (15.1, 25.0),  (25.1, 40.0)),
        "power_consumption":  ((2.0,  10.0),  (10.1, 18.0),  (18.1, 30.0)),
        "operating_hours":    ((0,    8760),  (0,    8760),  (0,    8760)),
    },
    "Generator": {
        "temperature":        ((60.0, 90.0),  (90.1, 110.0), (110.1, 140.0)),
        "vibration":          ((0.5,  2.0),   (2.01, 4.0),   (4.01,  8.0)),
        "pressure":           ((50,   150),   (151,  200),   (201,   280)),
        "current":            ((50.0, 150.0), (150.1,200.0), (200.1, 280.0)),
        "power_consumption":  ((50.0, 200.0), (200.1,300.0), (300.1, 450.0)),
        "operating_hours":    ((0,    8760),  (0,    8760),  (0,     8760)),
    },
    "AHU": {
        "temperature":        ((15.0, 25.0),  (25.1, 35.0),  (35.1, 50.0)),
        "vibration":          ((0.1,  1.0),   (1.01, 2.0),   (2.01, 4.0)),
        "pressure":           ((50,   200),   (201,  300),   (301,  450)),
        "current":            ((3.0,  10.0),  (10.1, 18.0),  (18.1, 30.0)),
        "power_consumption":  ((1.5,  8.0),   (8.01, 15.0),  (15.1, 25.0)),
        "operating_hours":    ((0,    8760),  (0,    8760),  (0,    8760)),
    },
    "Elevator": {
        "temperature":        ((20.0, 35.0),  (35.1, 50.0),  (50.1, 70.0)),
        "vibration":          ((0.1,  0.8),   (0.81, 1.8),   (1.81, 3.5)),
        "pressure":           (None,          None,           None),
        "current":            ((5.0,  20.0),  (20.1, 35.0),  (35.1, 55.0)),
        "power_consumption":  ((3.0,  12.0),  (12.1, 20.0),  (20.1, 35.0)),
        "operating_hours":    ((0,    8760),  (0,    8760),  (0,    8760)),
    },
}

_MODE_INDEX = {
    Condition.NORMAL: 0,
    Condition.WARNING: 1,
    Condition.CRITICAL: 2,
}

_FIELDS = ["temperature", "vibration", "pressure", "current", "power_consumption", "operating_hours"]


def _rand(rng):
    if rng is None:
        return None
    return round(random.uniform(rng[0], rng[1]), 3)


def generate_readings(asset, mode: str, count: int, spread_minutes: int = 60) -> list[dict]:
    """Return a list of `count` simulated reading dicts for *asset* in *mode*."""
    profile = _PROFILES.get(asset.asset_type, _PROFILES["Pump"])
    idx = _MODE_INDEX.get(mode, 0)
    now = datetime.now(timezone.utc)
    readings = []
    for i in range(count):
        ts = now - timedelta(minutes=(count - 1 - i) * (spread_minutes / max(count, 1)))
        rec = {
            "asset_id": asset.id,
            "data_source": "simulator",
            "condition": mode,
            "timestamp": ts,
        }
        for field in _FIELDS:
            ranges = profile.get(field)
            if ranges is None:
                rec[field] = None
                continue
            rng = ranges[idx]
            rec[field] = _rand(rng)
        readings.append(rec)
    return readings
