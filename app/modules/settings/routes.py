import os
import shutil
import zipfile
from datetime import datetime
from uuid import uuid4

from flask import Blueprint, flash, redirect, render_template, request, send_file, url_for
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.auth.services import get_current_user
from app.modules.branches.models import Branch
from app.modules.settings.models import AuditLog, SystemSetting
from app.modules.settings.services import SettingsService

settings_bp = Blueprint("settings", __name__, url_prefix="/settings")


@settings_bp.route("", methods=["GET", "POST"])
@permission_required("permissions.manage")
def index():
    SettingsService.ensure_defaults()
    if request.method == "POST":
        SettingsService.update(request.form.to_dict(), get_current_user().id)
        SettingsService.log("update", "system_settings", details="تم تحديث إعدادات النظام", user_id=get_current_user().id)
        db.session.commit()
        flash("تم حفظ إعدادات النظام", "success")
        return redirect(url_for("settings.index"))

    settings = {item.key: item for item in SystemSetting.query.order_by(SystemSetting.key.asc()).all()}
    return render_template("modules/settings/index.html", settings=settings)


@settings_bp.route("/logo", methods=["POST"])
@permission_required("permissions.manage")
def upload_logo():
    file = request.files.get("logo")
    if file is None or not file.filename:
        flash("اختر شعارًا للرفع", "error")
        return redirect(url_for("settings.index"))

    if not file.filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg")):
        flash("صيغة الشعار غير مدعومة", "error")
        return redirect(url_for("settings.index"))

    logo_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "static", "uploads", "company"))
    os.makedirs(logo_dir, exist_ok=True)
    filename = secure_filename(file.filename)
    path = os.path.join(logo_dir, filename)
    file.save(path)
    relative = f"uploads/company/{filename}"
    setting = SystemSetting.query.filter_by(key="company_logo").first()
    if setting:
        setting.value = relative
        setting.updated_by_id = get_current_user().id
    db.session.commit()
    SettingsService.log("upload", "company_logo", details=relative, user_id=get_current_user().id)
    db.session.commit()
    flash("تم رفع شعار الشركة", "success")
    return redirect(url_for("settings.index"))


@settings_bp.route("/branches", methods=["GET", "POST"])
@permission_required("permissions.manage")
def save_branch():
    if request.method == "GET":
        branches = Branch.query.order_by(Branch.name.asc()).all()
        return render_template("modules/settings/branches.html", branches=branches)

    branch_id = request.form.get("branch_id", type=int)
    branch = db.session.get(Branch, branch_id) if branch_id else Branch()
    is_new_branch = branch_id is None
    branch.name = request.form.get("name", "").strip()
    branch.address = request.form.get("address", "").strip() or None
    branch.phone = request.form.get("phone", "").strip() or None
    branch.is_active = request.form.get("is_active") == "on"
    if not branch.name:
        flash("اسم الفرع مطلوب", "error")
        return redirect(url_for("settings.save_branch"))

    if is_new_branch:
        branch.code = f"TMP-{uuid4().hex}"
    db.session.add(branch)
    try:
        if is_new_branch:
            db.session.flush()
            sequence = branch.id
            while True:
                code = f"BR-{sequence:05d}"
                if not Branch.query.filter_by(code=code).first():
                    branch.code = code
                    break
                sequence += 1
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("تعذر إنشاء رمز فريد للفرع، حاول مرة أخرى", "error")
        return redirect(url_for("settings.save_branch"))
    SettingsService.log("save", "branch", branch.id, details=branch.name, user_id=get_current_user().id)
    db.session.commit()
    flash("تم حفظ الفرع", "success")
    return redirect(url_for("settings.save_branch"))


@settings_bp.route("/backup", methods=["POST"])
@permission_required("permissions.manage")
def create_backup():
    backup_dir = os.path.abspath(os.environ.get("BACKUP_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "backups")))
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    database_url = os.environ.get("DATABASE_URL", "")

    if database_url.startswith("postgres"):
        flash("النسخة الاحتياطية PostgreSQL تُنفذ عبر pg_dump CLI من الخادم؛ استخدم النسخ اليومية المجدولة", "error")
        return redirect(url_for("settings.index"))

    sqlite_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "instance", "elomda.db"))
    archive_path = os.path.join(backup_dir, f"elomda-{timestamp}.zip")
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        if os.path.isfile(sqlite_path):
            archive.write(sqlite_path, "database/elomda.db")
        uploads_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "static", "uploads"))
        if os.path.isdir(uploads_root):
            for root, dirs, names in os.walk(uploads_root):
                for name in names:
                    path = os.path.join(root, name)
                    archive.write(path, os.path.relpath(path, os.path.dirname(uploads_root)).replace("\\", "/"))

    SettingsService.log("backup", "system", details=archive_path, user_id=get_current_user().id)
    db.session.commit()
    flash("تم إنشاء النسخة الاحتياطية", "success")
    return redirect(url_for("settings.index"))


@settings_bp.route("/audit")
@permission_required("permissions.manage")
def audit():
    action = request.args.get("action", "").strip()
    query = AuditLog.query
    if action:
        query = query.filter(AuditLog.action.ilike(f"%{action}%"))
    pagination = query.order_by(AuditLog.created_at.desc()).paginate(page=request.args.get("page", 1, type=int), per_page=30, error_out=False)
    return render_template("modules/settings/audit.html", pagination=pagination, action=action)


@settings_bp.route("/files")
@permission_required("permissions.manage")
def files():
    upload_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "static", "uploads"))
    files = []
    if os.path.isdir(upload_root):
        for root, dirs, names in os.walk(upload_root):
            for name in names:
                path = os.path.join(root, name)
                relative = os.path.relpath(path, upload_root).replace("\\", "/")
                files.append({"name": name, "relative": relative, "size": os.path.getsize(path), "path": path})
    return render_template("modules/settings/files.html", files=files)


@settings_bp.route("/files/<path:relative>")
@permission_required("permissions.manage")
def download_file(relative):
    upload_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "static", "uploads"))
    path = os.path.abspath(os.path.join(upload_root, relative))
    if os.path.commonpath([upload_root, path]) != upload_root or not os.path.isfile(path):
        flash("الملف غير موجود", "error")
        return redirect(url_for("settings.files"))
    return send_file(path, as_attachment=True)
