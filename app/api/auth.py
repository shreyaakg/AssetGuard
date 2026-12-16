from functools import wraps
import hmac

from flask import current_app, g, request
from flask_login import current_user

from app.api.responses import api_error
from app.models.user import User


def api_role_required(*roles):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            authorization = request.headers.get("Authorization", "")
            scheme, _, supplied_token = authorization.partition(" ")
            expected_token = current_app.config.get("API_AUTH_TOKEN")
            if (
                scheme.lower() == "bearer"
                and supplied_token
                and expected_token
                and hmac.compare_digest(supplied_token, expected_token)
            ):
                api_user = (
                    User.query
                    .filter(User.is_active.is_(True), User.role.in_(roles))
                    .order_by(User.id)
                    .first()
                )
                if api_user is None:
                    return api_error(
                        "No active API operator with the required role is configured.",
                        503,
                        "api_unavailable",
                    )
                g.api_user_id = api_user.id
                return view(*args, **kwargs)
            if not current_user.is_authenticated:
                return api_error("Authentication required.", 401, "unauthorized")
            if current_user.role not in roles:
                return api_error("Insufficient permissions.", 403, "forbidden")
            g.api_user_id = current_user.id
            return view(*args, **kwargs)
        return wrapped
    return decorate


def api_payload():
    if not request.is_json:
        return None, api_error("Content-Type must be application/json.", 415, "unsupported_media_type")
    payload = request.get_json(silent=True)
    if payload is None:
        return None, api_error("Request body must contain valid JSON.", 400, "invalid_json")
    if not isinstance(payload, (dict, list)):
        return None, api_error(
            "JSON body must be an object or an array of objects.",
            400,
            "invalid_payload",
        )
    return payload, None
