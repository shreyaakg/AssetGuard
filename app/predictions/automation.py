"""Persist predictions and apply alert, work-order, and asset-status updates."""
import math

from app import db
from app.models.alert import Alert, AlertOccurrence, AlertSeverity, AlertStatus
from app.models.asset import Asset, AssetStatus
from app.models.prediction import Prediction
from app.models.sensor import Condition, SensorReading
from app.models.work_order import WorkOrder, WorkOrderPriority, WorkOrderStatus

WARNING_PROBABILITY = 0.4
CRITICAL_PROBABILITY = 0.75

WARNING_ALERT_TITLE = "Sensor condition warning"
CRITICAL_ALERT_TITLE = "Critical sensor condition"
CRITICAL_WORK_ORDER_TITLE = "Inspect critical sensor condition"

_ACTIVE_ALERT_STATUSES = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)
_ACTIVE_WORK_ORDER_STATUSES = (
    WorkOrderStatus.OPEN,
    WorkOrderStatus.IN_PROGRESS,
    WorkOrderStatus.ON_HOLD,
)
_CONDITION_RANK = {
    Condition.NORMAL: 0,
    Condition.WARNING: 1,
    Condition.CRITICAL: 2,
}


def _effective_condition(reading: SensorReading, failure_probability: float) -> str:
    if failure_probability >= CRITICAL_PROBABILITY:
        predicted_condition = Condition.CRITICAL
    elif failure_probability >= WARNING_PROBABILITY:
        predicted_condition = Condition.WARNING
    else:
        predicted_condition = Condition.NORMAL

    reading_condition = reading.condition
    if reading_condition not in _CONDITION_RANK:
        reading_condition = Condition.NORMAL
    return max(
        (reading_condition, predicted_condition),
        key=lambda condition: _CONDITION_RANK[condition],
    )


def _create_alert_if_missing(
    asset_id: int,
    condition: str,
    message: str,
) -> bool:
    if condition == Condition.WARNING:
        title = WARNING_ALERT_TITLE
        severity = AlertSeverity.HIGH
    elif condition == Condition.CRITICAL:
        title = CRITICAL_ALERT_TITLE
        severity = AlertSeverity.CRITICAL
    else:
        return False

    existing = Alert.query.filter(
        Alert.asset_id == asset_id,
        Alert.title == title,
        Alert.status.in_(_ACTIVE_ALERT_STATUSES),
    ).first()
    if existing is not None:
        db.session.add(AlertOccurrence(alert=existing, message=message))
        return False

    db.session.add(Alert(
        asset_id=asset_id,
        title=title,
        message=message,
        severity=severity,
        status=AlertStatus.OPEN,
    ))
    return True


def _create_work_order_if_missing(asset_id: int, created_by_id: int, message: str) -> bool:
    existing = WorkOrder.query.filter(
        WorkOrder.asset_id == asset_id,
        WorkOrder.title == CRITICAL_WORK_ORDER_TITLE,
        WorkOrder.status.in_(_ACTIVE_WORK_ORDER_STATUSES),
    ).first()
    if existing is not None:
        return False

    db.session.add(WorkOrder(
        asset_id=asset_id,
        title=CRITICAL_WORK_ORDER_TITLE,
        description=message,
        priority=WorkOrderPriority.URGENT,
        status=WorkOrderStatus.OPEN,
        created_by_id=created_by_id,
    ))
    return True


def _record_condition_actions(
    reading: SensorReading,
    created_by_id: int,
    condition: str,
    failure_probability: float | None = None,
    update_asset_status: bool = False,
) -> dict:
    latest = (
        SensorReading.query
        .filter_by(asset_id=reading.asset_id)
        .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .first()
    )
    if latest is None or latest.id != reading.id:
        return {
            "asset_status": None,
            "status_updated": False,
            "alert_created": False,
            "work_order_created": False,
        }

    asset_status = None
    if update_asset_status:
        asset = db.session.get(Asset, reading.asset_id)
        if asset is None:
            raise LookupError(f"Asset {reading.asset_id} for sensor reading was not found.")
        asset_status = {
            Condition.NORMAL: AssetStatus.HEALTHY,
            Condition.WARNING: AssetStatus.WARNING,
            Condition.CRITICAL: AssetStatus.CRITICAL,
        }[condition]
        asset.operating_status = asset_status

    probability_text = (
        f"estimated failure probability {failure_probability:.1%}"
        if failure_probability is not None
        else "ML prediction unavailable; based on the sensor condition"
    )
    message = (
        f"Automated {condition} condition from sensor reading {reading.id}; "
        f"{probability_text}."
    )
    created_alert = _create_alert_if_missing(reading.asset_id, condition, message)
    created_work_order = (
        _create_work_order_if_missing(reading.asset_id, created_by_id, message)
        if condition == Condition.CRITICAL
        else False
    )
    db.session.commit()

    return {
        "asset_status": asset_status,
        "status_updated": update_asset_status,
        "alert_created": created_alert,
        "work_order_created": created_work_order,
    }


def process_sensor_reading(reading: SensorReading, created_by_id: int) -> dict:
    """Predict from a saved reading and update automation records if it is latest.

    An unavailable model or insufficient sensor values leave the saved reading
    intact and return a warning. Older readings still receive a prediction, but
    cannot change the asset's current status or create alerts/work orders.
    """
    from app.ml.engine import (
        MIN_PREDICTION_FEATURES,
        estimate_rul,
        models_trained,
        predict,
    )

    features = {
        "temperature": reading.temperature,
        "vibration": reading.vibration,
        "pressure": reading.pressure,
        "current": reading.current,
        "power_consumption": reading.power_consumption,
        "operating_hours": reading.operating_hours,
    }
    valid_feature_count = 0
    for value in features.values():
        try:
            if value is not None and math.isfinite(float(value)):
                valid_feature_count += 1
        except (TypeError, ValueError, OverflowError):
            continue
    if valid_feature_count < MIN_PREDICTION_FEATURES:
        condition = (
            reading.condition
            if reading.condition in _CONDITION_RANK
            else Condition.NORMAL
        )
        return {
            "prediction": None,
            "warning": (
                f"At least {MIN_PREDICTION_FEATURES} sensor measurements are needed "
                "to run a prediction."
            ),
            **_record_condition_actions(
                reading, created_by_id, condition
            ),
        }
    if not models_trained():
        return {
            "prediction": None,
            "warning": "The saved ML model is unavailable; automated analysis was skipped.",
            **_record_condition_actions(
                reading,
                created_by_id,
                reading.condition if reading.condition in _CONDITION_RANK else Condition.NORMAL,
            ),
        }

    try:
        result = predict(features)
    except ValueError as exc:
        condition = (
            reading.condition
            if reading.condition in _CONDITION_RANK
            else Condition.NORMAL
        )
        return {
            "prediction": None,
            "warning": str(exc),
            **_record_condition_actions(
                reading, created_by_id, condition
            ),
        }

    rul = estimate_rul(result["failure_probability"], features)
    details = {
        "health_score": result["health_score"],
        "failure_probability": result["failure_probability"],
        "explanation": result["explanation"],
        "test_accuracy": result["test_accuracy"],
        "training_data_source": result["training_data_source"],
        **rul,
    }
    saved_features = {
        **features,
        "reading_id": reading.id,
        "reading_timestamp": reading.timestamp.isoformat() if reading.timestamp else None,
        "prediction": details,
    }
    db.session.add(Prediction(
        asset_id=reading.asset_id,
        prediction_type=result["prediction_type"],
        predicted_value=result["predicted_value"],
        confidence_score=result["confidence_score"],
        model_version=result["model_version"],
        input_features=saved_features,
    ))

    condition = _effective_condition(reading, result["failure_probability"])
    actions = _record_condition_actions(
        reading,
        created_by_id,
        condition,
        failure_probability=result["failure_probability"],
        update_asset_status=True,
    )
    if not actions["status_updated"]:
        db.session.commit()
    return {
        "prediction": result,
        "details": details,
        "warning": None,
        **actions,
    }
