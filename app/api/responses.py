from flask import jsonify


def api_error(message: str, status_code: int, code: str = "request_error", data=None, **legacy_fields):
    response = {
        "success": False,
        "error": {"code": code, "message": message},
    }
    if data is not None:
        response["data"] = data
    response.update(legacy_fields)
    return jsonify(response), status_code


def api_success(data: dict, status_code: int = 200, **legacy_fields):
    response = {"success": status_code < 400, "data": data}
    response.update(legacy_fields)
    return jsonify(response), status_code
