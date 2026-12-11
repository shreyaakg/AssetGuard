from datetime import datetime, timezone
from app import db


class Building(db.Model):
    __tablename__ = "buildings"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(128), nullable=False)
    location = db.Column(db.String(256))
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    assets = db.relationship("Asset", back_populates="building", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Building {self.name}>"
