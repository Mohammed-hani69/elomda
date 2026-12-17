from urllib.parse import urlsplit

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from app.modules.auth.decorators import login_required
from app.modules.auth.services import AuthenticationService, get_current_user


auth_bp = Blueprint("auth", __name__, url_prefix="")


def is_safe_redirect(target):
    if (
        not target
        or target != target.strip()
        or target.startswith("//")
        or "\\" in target
        or any(ord(char) < 32 for char in target)
    ):
        return False

    try:
        destination = urlsplit(target)
        if destination.scheme or destination.netloc or not destination.path.startswith("/"):
            return False
    except ValueError:
        return False

    script_root = request.script_root.rstrip("/")
    return not script_root or destination.path == script_root or destination.path.startswith(f"{script_root}/")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if get_current_user() is not None:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        remember = request.form.get("remember") == "on"

        user, error = AuthenticationService.authenticate(username, password)
        if user is None:
            flash(error, "error")
            return render_template("auth/login.html"), 401

        AuthenticationService.create_session(user, remember)
        next_url = request.form.get("next") or request.args.get("next")
        if is_safe_redirect(next_url):
            if urlsplit(next_url).path.rstrip("/") == request.script_root.rstrip("/"):
                return redirect(url_for("dashboard.index"))
            return redirect(next_url)
        return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    AuthenticationService.clear_session()
    flash("تم تسجيل الخروج بنجاح", "success")
    return redirect(url_for("auth.login"))


@auth_bp.route("/branches/switch", methods=["POST"])
@login_required
def switch_branch():
    try:
        branch_id = int(request.form.get("branch_id", 0))
    except (TypeError, ValueError):
        branch_id = 0

    if not AuthenticationService.switch_branch(branch_id):
        flash("هذا الفرع غير مسموح لحسابك", "error")
    else:
        flash("تم تغيير الفرع النشط", "success")

    return redirect(request.referrer or url_for("dashboard.index"))
