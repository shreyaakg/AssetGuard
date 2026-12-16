from datetime import datetime, timezone
from app import db


class AlertSeverity:
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertStatus:
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class Alert(db.Model):
    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(256), nullable=False)
    message = db.Column(db.Text, nullable=False)
    severity = db.Column(db.String(32), default=AlertSeverity.MEDIUM, nullable=False)
    status = db.Column(db.String(32), default=AlertStatus.OPEN, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    acknowledged_at = db.Column(db.DateTime)
    resolved_at = db.Column(db.DateTime)

    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)
    acknowledged_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    asset = db.relationship("Asset", back_populates="alerts")
    acknowledged_by = db.relationship("User", foreign_keys=[acknowledged_by_id])
    occurrences = db.relationship(
        "AlertOccurrence",
        back_populates="alert",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )

    @property
    def occurrence_count(self) -> int:
        return 1 + self.occurrences.count()

    def __repr__(self) -> str:
        return f"<Alert [{self.severity}] {self.title}>"


class AlertOccurrence(db.Model):
    __tablename__ = "alert_occurrences"

    id = db.Column(db.Integer, primary_key=True)
    occurred_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    message = db.Column(db.Text, nullable=False)
    alert_id = db.Column(db.Integer, db.ForeignKey("alerts.id"), nullable=False, index=True)

    alert = db.relationship("Alert", back_populates="occurrences")
