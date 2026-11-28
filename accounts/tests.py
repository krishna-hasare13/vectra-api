"""
Automated tests for VECTRA Phase 3: Authentication, RBAC, and User Management.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.roles import (
    ROLE_ADMIN,
    ROLE_AUDITOR,
    ROLE_TECHNICIAN,
    ensure_role_groups,
    get_user_role,
)
from accounts.tokens import get_tokens_for_user

User = get_user_model()


class BaseAuthTestCase(TestCase):
    """Sets up role groups and test users across Admin, Auditor, and Technician."""

    def setUp(self):
        self.groups = ensure_role_groups()

        self.admin_user = User.objects.create_user(
            username="admin_test", password="Password123!"
        )
        self.admin_user.groups.add(self.groups[ROLE_ADMIN])

        self.auditor_user = User.objects.create_user(
            username="auditor_test", password="Password123!"
        )
        self.auditor_user.groups.add(self.groups[ROLE_AUDITOR])

        self.tech_user = User.objects.create_user(
            username="tech_test", password="Password123!"
        )
        self.tech_user.groups.add(self.groups[ROLE_TECHNICIAN])

        self.client = APIClient()

    def get_jwt_tokens(self, user):
        refresh = get_tokens_for_user(user)
        return str(refresh.access_token), str(refresh)


# ===========================================================================
# 1. Authentication Tests
# ===========================================================================

class AuthenticationAPITests(BaseAuthTestCase):
    def test_successful_login_all_roles(self):
        for user, role_name in [
            (self.admin_user, ROLE_ADMIN),
            (self.auditor_user, ROLE_AUDITOR),
            (self.tech_user, ROLE_TECHNICIAN),
        ]:
            response = self.client.post(
                "/api/v1/auth/login/",
                {"username": user.username, "password": "Password123!"},
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertIn("access", response.data)
            self.assertIn("refresh", response.data)
            self.assertIn("user", response.data)
            self.assertEqual(response.data["user"]["username"], user.username)
            self.assertEqual(response.data["user"]["role"], role_name)
            self.assertTrue(response.data["user"]["is_active"])

    def test_invalid_credentials_rejected(self):
        response = self.client.post(
            "/api/v1/auth/login/",
            {"username": self.admin_user.username, "password": "WrongPassword"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertNotIn("access", response.data)

    def test_inactive_user_login_rejected(self):
        self.tech_user.is_active = False
        self.tech_user.save()

        response = self.client.post(
            "/api/v1/auth/login/",
            {"username": self.tech_user.username, "password": "Password123!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_user_with_no_role_rejected(self):
        norole_user = User.objects.create_user(username="norole", password="Password123!")
        response = self.client.post(
            "/api/v1/auth/login/",
            {"username": "norole", "password": "Password123!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_user_with_multiple_roles_rejected(self):
        multirole_user = User.objects.create_user(username="multirole", password="Password123!")
        multirole_user.groups.add(self.groups[ROLE_AUDITOR], self.groups[ROLE_TECHNICIAN])

        response = self.client.post(
            "/api/v1/auth/login/",
            {"username": "multirole", "password": "Password123!"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_current_user_profile_returned(self):
        access, _ = self.get_jwt_tokens(self.auditor_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "auditor_test")
        self.assertEqual(response.data["role"], ROLE_AUDITOR)
        self.assertTrue(response.data["is_active"])
        self.assertNotIn("password", response.data)

    def test_unauthenticated_protected_request_rejected(self):
        response = self.client.get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_refresh_rotation_and_blacklist(self):
        access, refresh = self.get_jwt_tokens(self.tech_user)

        response = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": refresh},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        new_refresh = response.data["refresh"]
        self.assertNotEqual(refresh, new_refresh)

        # Attempting to reuse the rotated old refresh token must be rejected
        fail_response = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": refresh},
            format="json",
        )
        self.assertEqual(fail_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_logout_blacklists_correct_token(self):
        access, refresh = self.get_jwt_tokens(self.tech_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.post(
            "/api/v1/auth/logout/",
            {"refresh": refresh},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        # The refresh token should now be rejected for token refresh
        refresh_response = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": refresh},
            format="json",
        )
        self.assertEqual(refresh_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_user_cannot_blacklist_another_users_token(self):
        _, tech_refresh = self.get_jwt_tokens(self.tech_user)
        auditor_access, _ = self.get_jwt_tokens(self.auditor_user)

        # Auditor tries to logout using Technician's refresh token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {auditor_access}")
        response = self.client.post(
            "/api/v1/auth/logout/",
            {"refresh": tech_refresh},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Technician's refresh token should still be valid
        refresh_response = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": tech_refresh},
            format="json",
        )
        self.assertEqual(refresh_response.status_code, status.HTTP_200_OK)


# ===========================================================================
# 2. Authorization & RBAC Tests
# ===========================================================================

class AuthorizationRBACTests(BaseAuthTestCase):
    def test_admin_can_access_user_management(self):
        access, _ = self.get_jwt_tokens(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.get("/api/v1/users/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_auditor_and_technician_cannot_access_user_management(self):
        for user in [self.auditor_user, self.tech_user]:
            access, _ = self.get_jwt_tokens(user)
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

            response = self.client.get("/api/v1/users/")
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_existing_access_token_cannot_authenticate_deactivated_user(self):
        access, _ = self.get_jwt_tokens(self.tech_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        # Initially active
        res_ok = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res_ok.status_code, status.HTTP_200_OK)

        # Deactivate user
        self.tech_user.is_active = False
        self.tech_user.save()

        # Same token must now be rejected
        res_blocked = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res_blocked.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_deactivated_user_cannot_refresh_token(self):
        _, refresh = self.get_jwt_tokens(self.tech_user)

        self.tech_user.is_active = False
        self.tech_user.save()

        response = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": refresh},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_role_change_takes_effect_immediately(self):
        access, _ = self.get_jwt_tokens(self.tech_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        # Initially Technician
        res1 = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res1.data["role"], ROLE_TECHNICIAN)

        # Switch role in DB to Auditor
        self.tech_user.groups.remove(self.groups[ROLE_TECHNICIAN])
        self.tech_user.groups.add(self.groups[ROLE_AUDITOR])

        # Immediate next request shows new role
        res2 = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res2.data["role"], ROLE_AUDITOR)

    def test_auth_me_rejects_user_without_recognized_role(self):
        norole_user = User.objects.create_user(username="norole_me", password="Password123!")
        access, _ = self.get_jwt_tokens(norole_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_auth_me_rejects_user_with_multiple_recognized_roles(self):
        multirole_user = User.objects.create_user(username="multirole_me", password="Password123!")
        multirole_user.groups.add(self.groups[ROLE_ADMIN], self.groups[ROLE_AUDITOR])
        access, _ = self.get_jwt_tokens(multirole_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_pre_deactivation_access_token_cannot_regain_access_after_reactivation(self):
        admin_access, _ = self.get_jwt_tokens(self.admin_user)
        tech_access, _ = self.get_jwt_tokens(self.tech_user)

        # Tech accesses /auth/me/ initially
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tech_access}")
        res_init = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res_init.status_code, status.HTTP_200_OK)

        # Admin deactivates Technician
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_access}")
        res_deact = self.client.patch(
            f"/api/v1/users/{self.tech_user.id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(res_deact.status_code, status.HTTP_200_OK)

        # Verify access token is rejected during deactivation
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tech_access}")
        res_deact_access = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res_deact_access.status_code, status.HTTP_401_UNAUTHORIZED)

        # Admin reactivates Technician
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_access}")
        res_react = self.client.patch(
            f"/api/v1/users/{self.tech_user.id}/",
            {"is_active": True},
            format="json",
        )
        self.assertEqual(res_react.status_code, status.HTTP_200_OK)

        # The PRE-deactivation access token must STILL be rejected after reactivation
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tech_access}")
        res_react_access = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res_react_access.status_code, status.HTTP_401_UNAUTHORIZED)


# ===========================================================================
# 3. User Management Tests
# ===========================================================================

class UserManagementAPITests(BaseAuthTestCase):
    def setUp(self):
        super().setUp()
        admin_access, _ = self.get_jwt_tokens(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_access}")

    def test_admin_creates_auditor_and_technician(self):
        for role_name in [ROLE_AUDITOR, ROLE_TECHNICIAN]:
            username = f"new_{role_name.lower()}"
            response = self.client.post(
                "/api/v1/users/",
                {
                    "username": username,
                    "password": "ValidPassword99#",
                    "role": role_name,
                },
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(response.data["username"], username)
            self.assertEqual(response.data["role"], role_name)
            self.assertNotIn("password", response.data)

            # Verify in DB
            user = User.objects.get(username=username)
            self.assertEqual(get_user_role(user), role_name)
            self.assertTrue(user.check_password("ValidPassword99#"))

    def test_admin_cannot_create_admin_account(self):
        response = self.client.post(
            "/api/v1/users/",
            {
                "username": "rogue_admin",
                "password": "ValidPassword99#",
                "role": ROLE_ADMIN,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(username="rogue_admin").exists())

    def test_duplicate_username_rejected(self):
        response = self.client.post(
            "/api/v1/users/",
            {
                "username": self.tech_user.username,
                "password": "ValidPassword99#",
                "role": ROLE_TECHNICIAN,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_password_rejected(self):
        response = self.client.post(
            "/api/v1/users/",
            {
                "username": "short_pass_user",
                "password": "123",
                "role": ROLE_TECHNICIAN,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_privilege_escalation_fields_rejected(self):
        response = self.client.post(
            "/api/v1/users/",
            {
                "username": "escalated_user",
                "password": "ValidPassword99#",
                "role": ROLE_TECHNICIAN,
                "is_staff": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_user_role_change_persists(self):
        response = self.client.patch(
            f"/api/v1/users/{self.tech_user.id}/",
            {"role": ROLE_AUDITOR},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["role"], ROLE_AUDITOR)

        self.tech_user.refresh_from_db()
        self.assertEqual(get_user_role(self.tech_user), ROLE_AUDITOR)

    def test_user_deactivation_and_reactivation(self):
        _, tech_refresh = self.get_jwt_tokens(self.tech_user)

        # Deactivate
        deact_res = self.client.patch(
            f"/api/v1/users/{self.tech_user.id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(deact_res.status_code, status.HTTP_200_OK)
        self.assertFalse(deact_res.data["is_active"])

        self.tech_user.refresh_from_db()
        self.assertFalse(self.tech_user.is_active)

        # Reactivate
        react_res = self.client.patch(
            f"/api/v1/users/{self.tech_user.id}/",
            {"is_active": True},
            format="json",
        )
        self.assertEqual(react_res.status_code, status.HTTP_200_OK)
        self.assertTrue(react_res.data["is_active"])

        # Old refresh token remains blacklisted/invalid even after reactivation
        refresh_res = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": tech_refresh},
            format="json",
        )
        self.assertIn(refresh_res.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_401_UNAUTHORIZED])

        # Verify reactivated user can log in with original password
        login_res = self.client.post(
            "/api/v1/auth/login/",
            {"username": self.tech_user.username, "password": "Password123!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertIn("access", login_res.data)

    def test_admin_cannot_deactivate_or_modify_other_admin(self):
        other_admin = User.objects.create_user(username="other_admin", password="Password123!")
        other_admin.groups.add(self.groups[ROLE_ADMIN])

        response = self.client.patch(
            f"/api/v1/users/{other_admin.id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_cannot_self_deactivate(self):
        response = self.client.patch(
            f"/api/v1/users/{self.admin_user.id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_password_reset_flow_and_token_invalidation(self):
        tech_access, tech_refresh = self.get_jwt_tokens(self.tech_user)

        # Reset password
        reset_res = self.client.post(
            f"/api/v1/users/{self.tech_user.id}/reset-password/",
            {"password": "NewSecretPassword100#"},
            format="json",
        )
        self.assertEqual(reset_res.status_code, status.HTTP_204_NO_CONTENT)

        # Verify old password fails
        login_old = self.client.post(
            "/api/v1/auth/login/",
            {"username": self.tech_user.username, "password": "Password123!"},
            format="json",
        )
        self.assertEqual(login_old.status_code, status.HTTP_400_BAD_REQUEST)

        # Verify new password succeeds
        login_new = self.client.post(
            "/api/v1/auth/login/",
            {"username": self.tech_user.username, "password": "NewSecretPassword100#"},
            format="json",
        )
        self.assertEqual(login_new.status_code, status.HTTP_200_OK)

        # Verify old refresh token is blacklisted
        refresh_res = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": tech_refresh},
            format="json",
        )
        self.assertEqual(refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

        # Verify existing access token is invalidated by CHECK_REVOKE_TOKEN
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tech_access}")
        access_res = self.client.get("/api/v1/auth/me/")
        self.assertEqual(access_res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_password_reset_rejected_for_admin_account(self):
        response = self.client.post(
            f"/api/v1/users/{self.admin_user.id}/reset-password/",
            {"password": "NewSecretPassword100#"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
