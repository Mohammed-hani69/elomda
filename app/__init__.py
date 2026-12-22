from datetime import timedelta
import logging
import os
from logging.handlers import RotatingFileHandler

from flask import Flask, request, session
from sqlalchemy.engine import make_url
from werkzeug.middleware.proxy_fix import ProxyFix

from app.extensions import db, migrate
from app.numbers import format_integer_number, format_number


def create_app(config_object=None):
    app = Flask(__name__)

    if config_object is None:
        app.config.from_object("app.config.Config")
    else:
        app.config.from_object(config_object)

    database_url = make_url(app.config["SQLALCHEMY_DATABASE_URI"])
    database_path = database_url.database
    if (
        database_url.get_backend_name() == "sqlite"
        and database_path
        and database_path != ":memory:"
        and not database_path.startswith("file:")
    ):
        os.makedirs(os.path.dirname(database_path), exist_ok=True)

    app.wsgi_app = ProxyFix(
        app.wsgi_app,
        x_prefix=app.config.get("PROXY_FIX_X_PREFIX", 0),
    )

    app.jinja_env.filters["number"] = format_number
    app.jinja_env.filters["integer_number"] = format_integer_number
    app.jinja_env.finalize = format_number

    app.config.setdefault("PERMANENT_SESSION_LIFETIME", timedelta(hours=int(os.environ.get("SESSION_LIFETIME_HOURS", "8"))))
    app.config.setdefault("MAX_CONTENT_LENGTH", int(os.environ.get("MAX_UPLOAD_MB", "20")) * 1024 * 1024)

    if not app.debug:
        logs_dir = os.path.join(app.instance_path, "logs")
        os.makedirs(logs_dir, exist_ok=True)
        handler = RotatingFileHandler(os.path.join(logs_dir, "elomda.log"), maxBytes=10 * 1024 * 1024, backupCount=5)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        handler.setLevel(logging.INFO)
        app.logger.addHandler(handler)
        app.logger.setLevel(logging.INFO)

    db.init_app(app)
    migrate.init_app(app, db)

    from app.modules.users import models as users_models  # noqa: F401
    from app.modules.branches import models as branches_models  # noqa: F401
    from app.modules.units import models as units_models  # noqa: F401
    from app.modules.products import models as products_models  # noqa: F401
    from app.modules.inventory import models as inventory_models  # noqa: F401
    from app.modules.suppliers import models as suppliers_models  # noqa: F401
    from app.modules.purchases import models as purchases_models  # noqa: F401
    from app.modules.customers import models as customers_models  # noqa: F401
    from app.modules.sales import models as sales_models  # noqa: F401
    from app.modules.accounting import models as accounting_models  # noqa: F401
    from app.modules.treasury import models as treasury_models  # noqa: F401
    from app.modules.expenses import models as expenses_models  # noqa: F401
    from app.modules.settings import models as settings_models  # noqa: F401

    from app.modules.auth.routes import auth_bp
    from app.modules.auth.services import get_current_user
    from app.modules.dashboard.routes import dashboard_bp
    from app.modules.products.routes import products_bp
    from app.modules.warehouses.routes import warehouses_bp
    from app.modules.inventory.routes import inventory_bp
    from app.modules.suppliers.routes import suppliers_bp
    from app.modules.purchases.routes import purchases_bp
    from app.modules.customers.routes import customers_bp
    from app.modules.sales.routes import sales_bp
    from app.modules.accounting.routes import accounting_bp
    from app.modules.treasury.routes import treasury_bp
    from app.modules.expenses.routes import expenses_bp
    from app.modules.settings.routes import settings_bp
    from app.modules.reports.routes import reports_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(warehouses_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(suppliers_bp)
    app.register_blueprint(purchases_bp)
    app.register_blueprint(customers_bp)
    app.register_blueprint(sales_bp)
    app.register_blueprint(accounting_bp)
    app.register_blueprint(treasury_bp)
    app.register_blueprint(expenses_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(reports_bp)

    @app.before_request
    def ensure_accounting_chart():
        if app.config.get("ACCOUNTING_CHART_READY"):
            return
        try:
            from app.modules.accounting.services import AccountingService
            AccountingService.ensure_default_accounts()
            app.config["ACCOUNTING_CHART_READY"] = True
        except Exception:
            db.session.rollback()

    @app.cli.command("create-admin")
    def create_admin():
        import click

        from app.extensions import db
        from app.modules.users.models import Permission, Role, User

        username = click.prompt("اسم المستخدم")
        full_name = click.prompt("الاسم الكامل")
        password = click.prompt("كلمة المرور", hide_input=True, confirmation_prompt=True)

        existing = User.query.filter_by(username=username.strip()).first()
        if existing:
            click.echo("اسم المستخدم موجود بالفعل")
            return

        admin_role = Role.query.filter_by(code="admin").first()
        if admin_role is None:
            admin_role = Role(code="admin", name="مدير النظام", is_active=True)
            db.session.add(admin_role)

        admin_role.permissions = Permission.query.filter_by(is_active=True).all()
        user = User(username=username.strip(), full_name=full_name.strip(), is_active=True)
        user.set_password(password)
        user.roles = [admin_role]
        db.session.add(user)
        db.session.commit()
        click.echo("تم إنشاء مسؤول النظام")

    @app.after_request
    def audit_mutations(response):
        if request.method in ("POST", "PUT", "DELETE") and 200 <= response.status_code < 400:
            from app.modules.settings.models import AuditLog

            user = get_current_user()
            db.session.add(AuditLog(
                user_id=user.id if user else None,
                action=request.method,
                entity_type=request.endpoint or "unknown",
                details=f"{request.method} {request.path}",
                ip_address=request.remote_addr,
            ))
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                app.logger.exception("Audit log could not be committed")
        return response

    @app.context_processor
    def inject_current_user():
        user = get_current_user()
        active_branch = None
        if user:
            active_branch_id = session.get("active_branch_id")
            active_branch = next((branch for branch in user.allowed_branches if branch.id == active_branch_id), None)
        return {"current_user": user, "active_branch": active_branch}

    return app
