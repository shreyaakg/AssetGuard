from datetime import datetime, timezone
from app import db


class MaintenanceFrequency:
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUALLY = "annually"

    ALL = [DAILY, WEEKLY, MONTHLY, QUARTERLY, ANNUALLY]


class MaintenanceSchedule(db.Model):
    __tablename__ = "maintenance_schedules"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(256), nullable=False)
    description = db.Column(db.Text)
    frequency = db.Column(db.String(32), nullable=False, default=MaintenanceFrequency.MONTHLY)
    next_due = db.Column(db.Date, nullable=False)
    last_performed = db.Column(db.Date)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    asset = db.relationship("Asset", backref=db.backref("maintenance_schedules", lazy="dynamic"))
    created_by = db.relationship("User", foreign_keys=[created_by_id])

    def __repr__(self) -> str:
        return f"<MaintenanceSchedule {self.title} ({self.frequency})>"
