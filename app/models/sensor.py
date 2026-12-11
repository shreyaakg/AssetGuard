from datetime import datetime, timezone
from app import db


class Sensor(db.Model):
    __tablename__ = "sensors"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    sensor_type = db.Column(db.String(64), nullable=False)  # temperature, vibration, pressure…
    unit = db.Column(db.String(32))  # °C, mm/s, bar…
    min_threshold = db.Column(db.Float)
    max_threshold = db.Column(db.Float)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)

    asset = db.relationship("Asset", back_populates="sensors")
    readings = db.relationship("SensorReading", back_populates="sensor", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Sensor {self.name} ({self.sensor_type})>"


class SensorReading(db.Model):
    __tablename__ = "sensor_readings"

    id = db.Column(db.Integer, primary_key=True)
    value = db.Column(db.Float, nullable=False)
    recorded_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), index=True
    )
    is_anomaly = db.Column(db.Boolean, default=False)

    sensor_id = db.Column(db.Integer, db.ForeignKey("sensors.id"), nullable=False)

    sensor = db.relationship("Sensor", back_populates="readings")

    def __repr__(self) -> str:
        return f"<SensorReading sensor={self.sensor_id} value={self.value}>"
