import unittest
from urllib.parse import parse_qs, urlsplit

from app import create_app
from app.extensions import db
from app.modules.users.models import User


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-only-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_SECURE = False
    PROXY_FIX_X_PREFIX = 1


class AuthSubpathTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.app_context = self.app.app_context()
        self.app_context.push()
        db.create_all()

        user = User(username="subpath-user", full_name="Subpath User", is_active=True)
        user.set_password("test-password")
        db.session.add(user)
        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def login_from_dashboard(self, environ_overrides=None, headers=None):
        protected = self.client.get(
            "/dashboard?tab=overview",
            environ_overrides=environ_overrides,
            headers=headers,
        )
        self.assertEqual(protected.status_code, 302)
        login_location = urlsplit(protected.headers["Location"])
        next_target = parse_qs(login_location.query)["next"][0]
        return self.client.post(
            "/login",
            data={
                "username": "subpath-user",
                "password": "test-password",
                "next": next_target,
            },
            environ_overrides=environ_overrides,
            headers=headers,
        )

    def test_login_redirects_to_dashboard_at_site_root(self):
        response = self.login_from_dashboard()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/dashboard?tab=overview")
        self.assertNotEqual(urlsplit(response.headers["Location"]).path, "/")

    def test_application_root_login_uses_canonical_dashboard_url(self):
        environ = {"SCRIPT_NAME": "/elomda"}
        protected = self.client.get("/", environ_overrides=environ)
        next_target = parse_qs(urlsplit(protected.headers["Location"]).query)["next"][0]
        response = self.client.post(
            "/login",
            data={
                "username": "subpath-user",
                "password": "test-password",
                "next": next_target,
            },
            environ_overrides=environ,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/elomda/dashboard")

    def test_login_preserves_script_name_and_requested_query(self):
        environ = {"SCRIPT_NAME": "/elomda"}
        response = self.login_from_dashboard(environ_overrides=environ)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/elomda/dashboard?tab=overview")
        dashboard = self.client.get("/dashboard", environ_overrides=environ)
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"/elomda/static/css/dashboard.css", dashboard.data)
        self.assertIn(b'/elomda/static/js/app.js', dashboard.data)
        self.assertIn(b'href="/elomda/dashboard"', dashboard.data)
        self.assertIn(b'action="/elomda/logout"', dashboard.data)

    def test_login_form_and_static_assets_use_mount_prefix(self):
        environ = {"SCRIPT_NAME": "/elomda"}
        response = self.client.get(
            "/login?next=%2Felomda%2Fdashboard",
            environ_overrides=environ,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'action="/elomda/login"', response.data)
        self.assertIn(b'value="/elomda/dashboard"', response.data)
        stylesheet = self.client.get(
            "/static/css/auth/login.css",
            environ_overrides=environ,
        )
        self.assertEqual(stylesheet.status_code, 200)
        stylesheet.close()

    def test_login_uses_forwarded_prefix_when_enabled(self):
        headers = {"X-Forwarded-Prefix": "/elomda"}
        response = self.login_from_dashboard(headers=headers)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/elomda/dashboard?tab=overview")
        self.assertEqual(self.client.get("/dashboard", headers=headers).status_code, 200)

    def test_session_is_retained_after_successful_login(self):
        response = self.login_from_dashboard(environ_overrides={"SCRIPT_NAME": "/elomda"})
        self.assertEqual(response.status_code, 302)

        dashboard = self.client.get("/dashboard", environ_overrides={"SCRIPT_NAME": "/elomda"})
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Subpath User", dashboard.data)

    def test_external_redirect_is_rejected(self):
        for target in ("https://attacker.example/", "//attacker.example/", "///attacker.example/"):
            with self.subTest(target=target):
                response = self.client.post(
                    "/login",
                    data={
                        "username": "subpath-user",
                        "password": "test-password",
                        "next": target,
                    },
                    environ_overrides={"SCRIPT_NAME": "/elomda"},
                )

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.headers["Location"], "/elomda/dashboard")

    def test_logout_uses_mount_prefix_and_clears_session(self):
        self.login_from_dashboard(environ_overrides={"SCRIPT_NAME": "/elomda"})
        response = self.client.post(
            "/logout",
            environ_overrides={"SCRIPT_NAME": "/elomda"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/elomda/login")
        dashboard = self.client.get(
            "/dashboard",
            environ_overrides={"SCRIPT_NAME": "/elomda"},
        )
        self.assertEqual(dashboard.status_code, 302)
        self.assertTrue(dashboard.headers["Location"].startswith("/elomda/login?next="))

    def test_unprefixed_redirect_is_not_allowed_inside_subpath_mount(self):
        response = self.client.post(
            "/login",
            data={
                "username": "subpath-user",
                "password": "test-password",
                "next": "/dashboard",
            },
            environ_overrides={"SCRIPT_NAME": "/elomda"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/elomda/dashboard")


if __name__ == "__main__":
    unittest.main()
