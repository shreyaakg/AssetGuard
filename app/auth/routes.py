import re
import hmac
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from app.models.user import User, Role

auth_bp = Blueprint("auth", __name__)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_ROLE_LABELS = {
    Role.ADMIN: "Admin",
    Role.MAINTENANCE_MANAGER: "Maintenance Manager",
    Role.TECHNICIAN: "Technician",
}

_ROLE_REDIRECTS = {
    Role.ADMIN: "main.dashboard",
    Role.MAINTENANCE_MANAGER: "main.dashboard",
    Role.TECHNICIAN: "main.dashboard",
}


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard_redirect"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        selected_role = request.form.get("role", "")

        if not email or not password or not selected_role:
            flash("Email, password and role are required.", "danger")
            return render_template("auth/login.html", roles=_ROLE_LABELS)

        if selected_role not in Role.ALL:
            flash("Invalid role selected.", "danger")
            return render_template("auth/login.html", roles=_ROLE_LABELS)

        user = User.query.filter_by(email=email, is_active=True).first()
        if not user or not user.check_password(password):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", roles=_ROLE_LABELS)

        if user.role != selected_role:
            flash(
                f"This account is not registered as {_ROLE_LABELS[selected_role]}. "
                f"Please select the correct role.",
                "danger",
            )
            return render_template("auth/login.html", roles=_ROLE_LABELS)

        login_user(user)
        next_page = request.args.get("next")
        return redirect(next_page or url_for(_ROLE_REDIRECTS[user.role]))

    return render_template("auth/login.html", roles=_ROLE_LABELS)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("auth.dashboard_redirect"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        error = None
        if not full_name:
            error = "Full name is required."
        elif not email:
            error = "Email address is required."
        elif not _EMAIL_RE.match(email):
            error = "Enter a valid email address."
        elif not password:
            error = "Password is required."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != confirm:
            error = "Passwords do not match."
        elif User.query.filter_by(email=email).first():
            error = "An account with that email already exists."

        if error:
            flash(error, "danger")
            return render_template("auth/register.html")

        user = User(full_name=full_name, email=email, role=Role.TECHNICIAN)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        flash("Account created. Please sign in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/dashboard")
@login_required
def dashboard_redirect():
    return redirect(url_for("main.dashboard"))


@auth_bp.route("/setup-admin", methods=["GET", "POST"])
def setup_admin():
    """One-time admin account creation. Disabled once any admin exists."""
    if User.query.filter_by(role=Role.ADMIN).first():
        flash("Admin account already exists. Use the normal login.", "info")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        setup_key = request.form.get("setup_key", "")

        import os
        expected_key = os.environ.get("ADMIN_SETUP_KEY", "").strip()

        error = None
        if not expected_key:
            error = "Admin setup is disabled until ADMIN_SETUP_KEY is configured."
        elif not hmac.compare_digest(setup_key, expected_key):
            error = "Invalid setup key."
        elif not full_name or not email or not password:
            error = "All fields are required."
        elif len(password) < 12:
            error = "Admin passwords must be at least 12 characters."
        elif password != confirm:
            error = "Passwords do not match."
        elif User.query.filter_by(email=email).first():
            error = "Email already in use."

        if error:
            flash(error, "danger")
            return render_template("auth/setup_admin.html")

        admin = User(full_name=full_name, email=email, role=Role.ADMIN)
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        flash("Admin account created. Please sign in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/setup_admin.html")
