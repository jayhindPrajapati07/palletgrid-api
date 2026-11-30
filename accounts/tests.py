from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuthToken, Role, User

PASSWORD = "test-Password-123"


class AuthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("tech1", password=PASSWORD, role=Role.TECHNICIAN)
        self.client = APIClient()

    def login(self, username="tech1", password=PASSWORD):
        return self.client.post("/api/auth/login/", {"username": username, "password": password}, format="json")

    def test_login_returns_token_that_authenticates(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["role"], "technician")
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
        self.assertEqual(self.client.get("/api/auth/me/").data["username"], "tech1")

    def test_wrong_password_is_rejected(self):
        self.assertEqual(self.login(password="wrong").status_code, 401)

    def test_logout_revokes_token(self):
        token = self.login().data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_logout_ends_only_that_session(self):
        first, second = APIClient(), APIClient()
        first.credentials(HTTP_AUTHORIZATION=f"Token {self.login().data['token']}")
        second.credentials(HTTP_AUTHORIZATION=f"Token {self.login().data['token']}")
        first.post("/api/auth/logout/")
        self.assertEqual(first.get("/api/auth/me/").status_code, 401)
        self.assertEqual(second.get("/api/auth/me/").status_code, 200)

    def test_expired_token_is_rejected(self):
        token = self.login().data["token"]
        AuthToken.objects.update(created_at=timezone.now() - timedelta(hours=13))
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_raw_token_is_not_stored(self):
        token = self.login().data["token"]
        self.assertFalse(AuthToken.objects.filter(key_hash=token).exists())


class UserAdministrationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin1", password=PASSWORD, role=Role.ADMIN)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def create_user(self, **overrides):
        body = {"username": "newuser", "password": "a-Strong-pass-42", "role": "auditor", **overrides}
        return self.client.post("/api/users/", body, format="json")

    def test_admin_creates_user_who_can_log_in(self):
        self.assertEqual(self.create_user().status_code, 201)
        login = APIClient().post(
            "/api/auth/login/", {"username": "newuser", "password": "a-Strong-pass-42"}, format="json"
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(login.data["user"]["role"], "auditor")

    def test_cannot_create_admin_or_weak_password_or_duplicate(self):
        self.assertEqual(self.create_user(role="admin").status_code, 400)
        self.assertEqual(self.create_user(password="12345").status_code, 400)
        self.create_user()
        self.assertEqual(self.create_user().status_code, 400)

    def test_change_role(self):
        user_id = self.create_user().data["id"]
        response = self.client.patch(f"/api/users/{user_id}/", {"role": "technician"}, format="json")
        self.assertEqual(response.data["role"], "technician")

    def test_removing_access_blocks_login_and_existing_session(self):
        user_id = self.create_user().data["id"]
        session = APIClient()
        token = session.post(
            "/api/auth/login/", {"username": "newuser", "password": "a-Strong-pass-42"}, format="json"
        ).data["token"]
        session.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(session.get("/api/auth/me/").status_code, 200)

        self.client.patch(f"/api/users/{user_id}/", {"is_active": False}, format="json")

        self.assertEqual(session.get("/api/auth/me/").status_code, 401)
        relogin = APIClient().post(
            "/api/auth/login/", {"username": "newuser", "password": "a-Strong-pass-42"}, format="json"
        )
        self.assertEqual(relogin.status_code, 401)

    def test_reset_password(self):
        user_id = self.create_user().data["id"]
        response = self.client.post(
            f"/api/users/{user_id}/set-password/", {"password": "another-Strong-pass-7"}, format="json"
        )
        self.assertEqual(response.status_code, 204)
        login = APIClient().post(
            "/api/auth/login/", {"username": "newuser", "password": "another-Strong-pass-7"}, format="json"
        )
        self.assertEqual(login.status_code, 200)

    def test_admin_accounts_cannot_be_changed_through_api(self):
        response = self.client.patch(f"/api/users/{self.admin.id}/", {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 403)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
