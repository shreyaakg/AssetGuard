from datetime import datetime, timezone
from app import db


class WorkOrderStatus:
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    ON_HOLD = "on_hold"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class WorkOrderPriority:
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class WorkOrder(db.Model):
    __tablename__ = "work_orders"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(256), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(32), default=WorkOrderStatus.OPEN, nullable=False)
    priority = db.Column(db.String(32), default=WorkOrderPriority.MEDIUM, nullable=False)
    scheduled_date = db.Column(db.DateTime)
    completed_date = db.Column(db.DateTime)
    estimated_hours = db.Column(db.Float)
    actual_hours = db.Column(db.Float)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)
    assigned_to_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    asset = db.relationship("Asset", back_populates="work_orders")
    assignee = db.relationship("User", foreign_keys=[assigned_to_id], back_populates="assigned_work_orders")
    creator = db.relationship("User", foreign_keys=[created_by_id], back_populates="created_work_orders")

    def __repr__(self) -> str:
        return f"<WorkOrder #{self.id} {self.title}>"
