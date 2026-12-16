from flask import Blueprint, abort, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app import csrf
from app.api.auth import api_role_required, api_payload
from app.api.responses import api_error, api_success
from app.auth.permissions import assigned_asset_ids
from app.models.prediction import Prediction
from app.models.asset import Asset
from app.models.sensor import SensorReading
from app.models.user import Role

predictions_bp = Blueprint("predictions", __name__)


def _sensor_training_data():
    import pandas as pd

    readings = SensorReading.query.all()
    return pd.DataFrame([{
        "temperature": reading.temperature,
        "vibration": reading.vibration,
        "pressure": reading.pressure,
        "current": reading.current,
        "power_consumption": reading.power_consumption,
        "operating_hours": reading.operating_hours,
        "condition": reading.condition,
    } for reading in readings])


@predictions_bp.route("/")
@login_required
def index():
    from app.ml.engine import estimate_rul, get_model_info

    page = request.args.get("page", 1, type=int)
    asset_id = request.args.get("asset_id", type=int)
    q = Prediction.query
    assets = Asset.query.order_by(Asset.asset_name).all()
    if current_user.role == Role.TECHNICIAN:
        allowed_ids = assigned_asset_ids(current_user.id)
        q = q.filter(Prediction.asset_id.in_(allowed_ids))
        assets = [asset for asset in assets if asset.id in allowed_ids]
    if asset_id:
        q = q.filter_by(asset_id=asset_id)
    predictions = q.order_by(Prediction.predicted_at.desc()).paginate(page=page, per_page=20, error_out=False)
    rul_results = {}
    for prediction in predictions.items:
        features = prediction.input_features if isinstance(prediction.input_features, dict) else {}
        saved_details = features.get("prediction", {})
        if isinstance(saved_details, dict) and "estimated_rul_days" in saved_details:
            rul_results[prediction.id] = saved_details
        else:
            failure_probability = (
                prediction.predicted_value
                if prediction.prediction_type == "failure_probability"
                else None
            )
            rul_results[prediction.id] = estimate_rul(failure_probability, features)
    return render_template("predictions/index.html", predictions=predictions,
                           assets=assets, asset_id=asset_id,
                           model_info=get_model_info(), rul_results=rul_results)


@predictions_bp.route("/run/<int:asset_id>", methods=["POST"])
@login_required
def run(asset_id):
    """Run ML prediction for an asset using its latest sensor reading."""
    if current_user.role == Role.TECHNICIAN and asset_id not in assigned_asset_ids(current_user.id):
        abort(404)
    Asset.query.get_or_404(asset_id)
    reading = (SensorReading.query
               .filter_by(asset_id=asset_id)
               .order_by(SensorReading.timestamp.desc())
               .first())
    if not reading:
        flash("No sensor readings found for this asset.", "warning")
        return redirect(url_for("assets.detail", asset_id=asset_id))

    from app.predictions.automation import process_sensor_reading
    outcome = process_sensor_reading(reading, current_user.id)
    if outcome["warning"]:
        flash(outcome["warning"], "warning")
        return redirect(url_for("assets.detail", asset_id=asset_id))

    result = outcome["prediction"]
    details = outcome["details"]
    estimated_rul = details["estimated_rul_days"]
    rul_summary = (
        f"{estimated_rul:.1f} days"
        if estimated_rul is not None
        else "unavailable due to insufficient sensor data"
    )
    flash(
        f"Prediction complete: health score {result['health_score']}/100, "
        f"estimated failure probability {result['failure_probability']:.1%}, "
        f"estimated RUL {rul_summary}. "
        f"Asset status: {outcome['asset_status'] or 'unchanged because this reading is older'}. "
        f"{'Alert created. ' if outcome['alert_created'] else ''}"
        f"{'Critical work order created. ' if outcome['work_order_created'] else ''}"
        f"Test accuracy {details['test_accuracy']:.1%}. {details['explanation']}",
        "success",
    )
    return redirect(url_for("assets.detail", asset_id=asset_id))


@predictions_bp.route("/train", methods=["GET", "POST"])
@login_required
def train():
    if not current_user.has_role(Role.ADMIN, Role.MAINTENANCE_MANAGER):
        flash("Access denied.", "danger")
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        from app.ml.engine import train as ml_train
        result = ml_train(_sensor_training_data())
        flash(
            f"Random Forest trained on {result['training_samples']} training "
            f"samples; holdout test accuracy {result['test_accuracy']:.1%}. "
            f"{result['source_description']}",
            "success",
        )
        return redirect(url_for("predictions.index"))
    return render_template("predictions/train.html")


@predictions_bp.route("/api/predict", methods=["POST"])
@csrf.exempt
@api_role_required(Role.ADMIN, Role.MAINTENANCE_MANAGER)
def api_predict():
    """JSON endpoint for predictions from a supplied sensor feature object."""
    from app.ml.engine import models_trained, predict
    data, error_response = api_payload()
    if error_response:
        return error_response
    if not isinstance(data, dict):
        return api_error("Prediction payload must be a JSON object.", 400, "invalid_payload")
    try:
        training_data = None if models_trained() else _sensor_training_data()
        result = predict(data, training_data)
    except ValueError as exc:
        return api_error(str(exc), 400, "validation_error")
    return api_success(result, 200, **result)
