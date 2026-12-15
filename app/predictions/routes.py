from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.prediction import Prediction
from app.models.asset import Asset
from app.models.sensor import SensorReading
from app.models.user import Role

predictions_bp = Blueprint("predictions", __name__)


@predictions_bp.route("/")
@login_required
def index():
    page = request.args.get("page", 1, type=int)
    asset_id = request.args.get("asset_id", type=int)
    q = Prediction.query
    if asset_id:
        q = q.filter_by(asset_id=asset_id)
    predictions = q.order_by(Prediction.predicted_at.desc()).paginate(page=page, per_page=20, error_out=False)
    assets = Asset.query.order_by(Asset.asset_name).all()
    return render_template("predictions/index.html", predictions=predictions,
                           assets=assets, asset_id=asset_id)


@predictions_bp.route("/run/<int:asset_id>", methods=["POST"])
@login_required
def run(asset_id):
    """Run ML prediction for an asset using its latest sensor reading."""
    from app.ml.engine import predict
    asset = Asset.query.get_or_404(asset_id)
    reading = (SensorReading.query
               .filter_by(asset_id=asset_id)
               .order_by(SensorReading.timestamp.desc())
               .first())
    if not reading:
        flash("No sensor readings found for this asset.", "warning")
        return redirect(url_for("assets.detail", asset_id=asset_id))

    features = {
        "temperature": reading.temperature,
        "vibration":   reading.vibration,
        "pressure":    reading.pressure,
        "current":     reading.current,
    }
    result = predict(features)
    p = Prediction(
        asset_id=asset_id,
        prediction_type=result["prediction_type"],
        predicted_value=result["predicted_value"],
        confidence_score=result["confidence_score"],
        model_version="1.0",
        input_features=features,
    )
    db.session.add(p)
    db.session.commit()
    flash(f"Prediction complete: {result['prediction_type']} = {result['predicted_value']}", "success")
    return redirect(url_for("assets.detail", asset_id=asset_id))


@predictions_bp.route("/train", methods=["GET", "POST"])
@login_required
def train():
    if not current_user.has_role(Role.ADMIN, Role.MAINTENANCE_MANAGER):
        flash("Access denied.", "danger")
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        from app.ml.engine import train as ml_train
        import pandas as pd
        readings = SensorReading.query.all()
        if len(readings) < 10:
            flash("Need at least 10 sensor readings to train.", "warning")
            return redirect(url_for("predictions.train"))
        df = pd.DataFrame([{
            "temperature": r.temperature,
            "vibration":   r.vibration,
            "pressure":    r.pressure,
            "current":     r.current,
        } for r in readings])
        result = ml_train(df)
        flash(f"Model trained on {result['anomaly_samples']} samples.", "success")
        return redirect(url_for("predictions.index"))
    return render_template("predictions/train.html")


@predictions_bp.route("/api/predict", methods=["POST"])
def api_predict():
    """JSON endpoint for external prediction requests."""
    from app.ml.engine import predict
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "No JSON body"}), 400
    result = predict(data)
    return jsonify(result), 200
