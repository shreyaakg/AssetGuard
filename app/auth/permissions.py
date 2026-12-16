from flask import abort
from flask_login import current_user

from app.models.user import Role
from app.models.work_order import WorkOrder


MANAGER_ROLES = (Role.ADMIN, Role.MAINTENANCE_MANAGER)


def assigned_asset_ids(user_id: int) -> list[int]:
    return [
        asset_id
        for (asset_id,) in WorkOrder.query.with_entities(WorkOrder.asset_id)
        .filter_by(assigned_to_id=user_id)
        .distinct()
        .all()
    ]


def require_manager():
    if not current_user.has_role(*MANAGER_ROLES):
        abort(403)


def require_asset_access(asset_id: int):
    if current_user.role == Role.TECHNICIAN and asset_id not in assigned_asset_ids(current_user.id):
        abort(404)


def require_alert_action(asset_id: int):
    require_asset_access(asset_id)
