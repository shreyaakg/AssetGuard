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
    if user.id == current_user.id:
        flash("Cannot change your own role.", "warning")
        return redirect(url_for("admin.users"))
    # Protect other admin accounts
    if user.role == Role.ADMIN and user.id != current_user.id:
        flash("Cannot change another admin's role.", "warning")
        return redirect(url_for("admin.users"))
    new_role = request.form.get("role")
    if new_role in Role.ALL:
        user.role = new_role
        db.session.commit()
        flash(f"Role updated to {new_role.replace('_', ' ').title()}.", "success")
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
    if user.role == Role.ADMIN:
        flash("Cannot deactivate another admin account.", "warning")
        return redirect(url_for("admin.users"))
    user.is_active = not user.is_active
    db.session.commit()
    flash(f"User {'activated' if user.is_active else 'deactivated'}.", "success")
    return redirect(url_for("admin.users"))


@admin_bp.route("/users/create", methods=["GET", "POST"])
@login_required
def create_user():
    redir = _require_admin()
    if redir:
        return redir
    if request.method == "POST":
        import re
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", Role.TECHNICIAN)

        error = None
        if not full_name or not email or not password:
            error = "All fields are required."
        elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            error = "Invalid email address."
        elif len(password) < (12 if role == Role.ADMIN else 8):
            error = "Admin passwords must be at least 12 characters." if role == Role.ADMIN else "Password must be at least 8 characters."
        elif role not in Role.ALL:
            error = "Invalid role."
        elif User.query.filter_by(email=email).first():
            error = "Email already in use."

        if error:
            flash(error, "danger")
            return render_template("admin/create_user.html", roles=Role.ALL)

        user = User(full_name=full_name, email=email, role=role)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash(f"User {full_name} created.", "success")
        return redirect(url_for("admin.users"))

    return render_template("admin/create_user.html", roles=Role.ALL)
