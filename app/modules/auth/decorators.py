from functools import wraps

from flask import abort, redirect, session, url_for

from app.modules.auth.services import get_current_user


def login_required(view):
    @wraps(view)
    def decorated_view(*args, **kwargs):
        user = get_current_user()
        if user is None:
            return redirect(url_for("auth.login", next=request_full_path()))
        return view(*args, **kwargs)

    return decorated_view


def permission_required(permission_code):
    def decorator(view):
        @wraps(view)
        @login_required
        def decorated_view(*args, **kwargs):
            user = get_current_user()
            if user is None or not user.has_permission(permission_code):
                abort(403)
            return view(*args, **kwargs)

        return decorated_view

    return decorator


def branch_required(view):
    @wraps(view)
    @login_required
    def decorated_view(*args, **kwargs):
        if session.get("active_branch_id") is None:
            abort(403)
        return view(*args, **kwargs)

    return decorated_view


def request_full_path():
    from flask import request
    return f"{request.script_root}{request.full_path}" if request.query_string else f"{request.script_root}{request.path}"
