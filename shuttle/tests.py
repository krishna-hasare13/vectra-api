"""
Automated model tests for the shuttle app.
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from shuttle.models import Shuttle


class ShuttleValidTests(TestCase):
    def test_valid_shuttle_creation(self):
        s = Shuttle(identifier="SH-001", status=Shuttle.Status.IDLE, battery_percentage=100)
        s.full_clean()
        s.save()
        self.assertEqual(str(s), "SH-001 [IDLE] 100%")

    def test_valid_battery_zero(self):
        s = Shuttle(identifier="SH-002", status=Shuttle.Status.OFFLINE, battery_percentage=0)
        s.full_clean()  # should not raise
        s.save()
        self.assertEqual(s.battery_percentage, 0)

    def test_all_valid_statuses(self):
        for i, status in enumerate(Shuttle.Status.values):
            s = Shuttle(identifier=f"SH-{10+i}", status=status, battery_percentage=50)
            s.full_clean()  # should not raise


class ShuttleBatteryTests(TestCase):
    def test_battery_below_zero_validation(self):
        s = Shuttle(identifier="SH-X", status=Shuttle.Status.IDLE, battery_percentage=-1)
        with self.assertRaises(ValidationError) as ctx:
            s.full_clean()
        self.assertIn("battery_percentage", ctx.exception.message_dict)

    def test_battery_above_100_validation(self):
        s = Shuttle(identifier="SH-Y", status=Shuttle.Status.BUSY, battery_percentage=101)
        with self.assertRaises(ValidationError) as ctx:
            s.full_clean()
        self.assertIn("battery_percentage", ctx.exception.message_dict)

    def test_battery_below_zero_at_db_level(self):
        """CheckConstraint catches values that bypass Python validation."""
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                # Use objects.create to bypass model save() / full_clean().
                Shuttle.objects.create(
                    identifier="SH-DB-LOW",
                    status="IDLE",
                    battery_percentage=-10,
                )

    def test_battery_above_100_at_db_level(self):
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                Shuttle.objects.create(
                    identifier="SH-DB-HIGH",
                    status="IDLE",
                    battery_percentage=200,
                )


class ShuttleStatusTests(TestCase):
    def test_invalid_status_validation(self):
        s = Shuttle(identifier="SH-Z", status="FLYING", battery_percentage=50)
        with self.assertRaises(ValidationError) as ctx:
            s.full_clean()
        self.assertIn("status", ctx.exception.message_dict)

    def test_invalid_status_at_db_level(self):
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                Shuttle.objects.create(
                    identifier="SH-DB-STATUS",
                    status="LAUNCHING",
                    battery_percentage=50,
                )


from django.contrib.auth.models import Group, User
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from accounts.models import UserAuthState
from accounts.roles import (
    ROLE_ADMIN,
    ROLE_AUDITOR,
    ROLE_TECHNICIAN,
    ensure_role_groups,
)
from accounts.tokens import get_tokens_for_user


class ShuttleAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_role_groups()
        admin_group = Group.objects.get(name=ROLE_ADMIN)
        auditor_group = Group.objects.get(name=ROLE_AUDITOR)
        tech_group = Group.objects.get(name=ROLE_TECHNICIAN)

        cls.admin_user = User.objects.create_user(
            username="test_admin_shuttle", password="password123", is_active=True
        )
        cls.admin_user.groups.add(admin_group)
        UserAuthState.objects.create(user=cls.admin_user, token_version=1)

        cls.auditor_user = User.objects.create_user(
            username="test_auditor_shuttle", password="password123", is_active=True
        )
        cls.auditor_user.groups.add(auditor_group)
        UserAuthState.objects.create(user=cls.auditor_user, token_version=1)

        cls.tech_user = User.objects.create_user(
            username="test_tech_shuttle", password="password123", is_active=True
        )
        cls.tech_user.groups.add(tech_group)
        UserAuthState.objects.create(user=cls.tech_user, token_version=1)

        cls.no_role_user = User.objects.create_user(
            username="test_norole_shuttle", password="password123", is_active=True
        )
        UserAuthState.objects.create(user=cls.no_role_user, token_version=1)

        cls.inactive_user = User.objects.create_user(
            username="test_inactive_shuttle", password="password123", is_active=False
        )
        cls.inactive_user.groups.add(tech_group)
        UserAuthState.objects.create(user=cls.inactive_user, token_version=1)

        cls.shuttle = Shuttle.objects.create(
            identifier="SH-001",
            status=Shuttle.Status.IDLE,
            battery_percentage=87,
        )

    def _auth(self, user):
        refresh = get_tokens_for_user(user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(refresh.access_token)}")

    def test_shuttle_get_success(self):
        url = reverse("shuttle-detail")
        self._auth(self.tech_user)
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["identifier"], "SH-001")
        self.assertEqual(response.data["status"], "IDLE")
        self.assertEqual(response.data["battery_level"], 87)

    def test_shuttle_role_access(self):
        url = reverse("shuttle-detail")

        # Admin
        self._auth(self.admin_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        # Auditor
        self._auth(self.auditor_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        # Technician
        self._auth(self.tech_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        # No role -> 403
        self._auth(self.no_role_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        # Anonymous -> 401
        self.client.credentials()
        self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Inactive -> 401
        self._auth(self.inactive_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_shuttle_not_found(self):
        Shuttle.objects.all().delete()
        url = reverse("shuttle-detail")
        self._auth(self.admin_user)
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("detail", response.data)

