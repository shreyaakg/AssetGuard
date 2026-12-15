from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user
from app import db
from app.models.user import User, Role

admin_bp = Blueprint("admin", __name__)


def _require_admin():
    if not current_user.has_role(Role.ADMIN):
        flash("Admin access required.", "danger")
        return redirect(url_for("main.dashboard"))


@admin_bp.route("/users")
@login_required
def users():
    redir = _require_admin()
    if redir:
        return redir
    all_users = User.query.order_by(User.full_name).all()
    return render_template("admin/users.html", users=all_users, roles=Role.ALL)


@admin_bp.route("/users/<int:user_id>/role", methods=["POST"])
@login_required
def change_role(user_id):
    redir = _require_admin()
    if redir:
        return redir
    user = User.query.get_or_404(user_id)
    new_role = request.form.get("role")
    if new_role in Role.ALL:
        user.role = new_role
        db.session.commit()
        flash(f"Role updated to {new_role}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@login_required
def toggle_active(user_id):
    redir = _require_admin()
    if redir:
        return redir
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash("Cannot deactivate your own account.", "warning")
        return redirect(url_for("admin.users"))
    user.is_active = not user.is_active
    db.session.commit()
    flash(f"User {'activated' if user.is_active else 'deactivated'}.", "success")
    return redirect(url_for("admin.users"))
