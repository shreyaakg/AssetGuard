from datetime import datetime, timezone
from app import db


class Building(db.Model):
    __tablename__ = "buildings"

    id = db.Column(db.Integer, primary_key=True)
    building_name = db.Column(db.String(128), nullable=False)
    building_code = db.Column(db.String(32), unique=True, nullable=True, index=True)
    location = db.Column(db.String(256))
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    assets = db.relationship("Asset", back_populates="building", lazy="dynamic")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "building_name": self.building_name,
            "building_code": self.building_code,
            "location": self.location,
            "description": self.description,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<Building {self.building_name}>"
