from flask import Blueprint, render_template, request

from app.modules.auth.decorators import login_required
from app.modules.reports.services import ReportService


dashboard_bp = Blueprint("dashboard", __name__, url_prefix="")


@dashboard_bp.route("/")
@dashboard_bp.route("/dashboard")
@login_required
def index():
    data = ReportService.dashboard(request.args)
    return render_template("dashboard/index.html", data=data)
