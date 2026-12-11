from datetime import datetime, timezone
from app import db


class Prediction(db.Model):
    __tablename__ = "predictions"

    id = db.Column(db.Integer, primary_key=True)
    prediction_type = db.Column(db.String(64), nullable=False)  # rul, failure_probability, anomaly
    predicted_value = db.Column(db.Float)          # RUL in days or failure probability 0–1
    confidence_score = db.Column(db.Float)         # model confidence 0–1
    model_version = db.Column(db.String(32))
    input_features = db.Column(db.JSON)            # snapshot of features used
    predicted_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)

    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)

    asset = db.relationship("Asset", back_populates="predictions")

    def __repr__(self) -> str:
        return f"<Prediction {self.prediction_type} asset={self.asset_id} value={self.predicted_value}>"
