from datetime import datetime, timezone

from flask import request, session

from app.extensions import db
from app.modules.users.models import LoginAttempt, User


class AuthenticationService:
    @staticmethod
    def authenticate(username, password):
        user = User.query.filter_by(username=username.strip()).first()

        if user is None:
            AuthenticationService.log_attempt(username, None, False, "unknown_user")
            return None, "اسم المستخدم أو كلمة المرور غير صحيحة"

        if not user.is_active:
            AuthenticationService.log_attempt(username, user.id, False, "inactive_user")
            return None, "الحساب غير نشط"

        if not user.check_password(password):
            AuthenticationService.log_attempt(username, user.id, False, "invalid_password")
            return None, "اسم المستخدم أو كلمة المرور غير صحيحة"

        AuthenticationService.log_attempt(username, user.id, True, "success")
        return user, None

    @staticmethod
    def create_session(user, remember=False):
        allowed_ids = {branch.id for branch in user.allowed_branches}
        default_branch_id = user.branch_id
        active_branch_id = default_branch_id if default_branch_id in allowed_ids else next(iter(allowed_ids), None)

        session.clear()
        session.permanent = bool(remember)
        session["user_id"] = user.id
        session["username"] = user.username
        session["full_name"] = user.full_name
        session["active_branch_id"] = active_branch_id

    @staticmethod
    def clear_session():
        session.clear()

    @staticmethod
    def switch_branch(branch_id):
        user = get_current_user()
        if user is None:
            return False

        allowed_ids = {branch.id for branch in user.allowed_branches}
        if branch_id not in allowed_ids:
            return False

        session["active_branch_id"] = branch_id
        return True

    @staticmethod
    def log_attempt(username, user_id, success, reason):
        attempt = LoginAttempt(
            username=(username or "")[:100],
            user_id=user_id,
            success=success,
            reason=reason,
            ip_address=request.remote_addr,
            user_agent=request.headers.get("User-Agent", "")[:255],
            attempted_at=datetime.now(timezone.utc),
        )
        db.session.add(attempt)
        db.session.commit()


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None

    user = db.session.get(User, user_id)
    return user if user and user.is_active else None
