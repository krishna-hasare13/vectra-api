"""
Automated tests for warehouse analytics summary and 7-day occupancy history APIs.
"""

import datetime
from zoneinfo import ZoneInfo
from django.contrib.auth.models import Group, User
from django.urls import reverse
from django.utils import timezone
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
from warehouse.models import Pallet, StockMovement, StorageLocation


class AnalyticsAPITestBase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        ensure_role_groups()
        admin_group = Group.objects.get(name=ROLE_ADMIN)
        auditor_group = Group.objects.get(name=ROLE_AUDITOR)
        tech_group = Group.objects.get(name=ROLE_TECHNICIAN)

        cls.admin_user = User.objects.create_user(
            username="test_admin", password="password123", is_active=True
        )
        cls.admin_user.groups.add(admin_group)
        UserAuthState.objects.create(user=cls.admin_user, token_version=1)

        cls.auditor_user = User.objects.create_user(
            username="test_auditor", password="password123", is_active=True
        )
        cls.auditor_user.groups.add(auditor_group)
        UserAuthState.objects.create(user=cls.auditor_user, token_version=1)

        cls.tech_user = User.objects.create_user(
            username="test_tech", password="password123", is_active=True
        )
        cls.tech_user.groups.add(tech_group)
        UserAuthState.objects.create(user=cls.tech_user, token_version=1)

        cls.inactive_user = User.objects.create_user(
            username="test_inactive", password="password123", is_active=False
        )
        cls.inactive_user.groups.add(auditor_group)
        UserAuthState.objects.create(user=cls.inactive_user, token_version=1)

        # Create standard 25 grid locations (A1 is transfer, B1-E5 are storage)
        for row in range(1, 6):
            for col in ["A", "B", "C", "D", "E"]:
                code = f"{col}{row}"
                StorageLocation.objects.create(
                    code=code,
                    row=row,
                    column=col,
                    is_transfer_point=(code == "A1"),
                )

    def _auth(self, user):
        refresh = get_tokens_for_user(user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {str(refresh.access_token)}")


class AnalyticsSummaryAPITests(AnalyticsAPITestBase):
    def test_summary_empty_warehouse(self):
        self._auth(self.auditor_user)
        url = reverse("analytics-summary")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total_capacity"], 24)
        self.assertEqual(response.data["occupied_count"], 0)
        self.assertEqual(response.data["free_count"], 24)
        self.assertEqual(response.data["occupancy_percentage"], 0.0)

    def test_summary_with_active_pallets(self):
        b1 = StorageLocation.objects.get(code="B1")
        b2 = StorageLocation.objects.get(code="B2")
        now = timezone.now()

        Pallet.objects.create(
            pallet_number="PLT-S1",
            barcode="BC-S1",
            product_name="Bearings",
            quantity=10,
            location=b1,
            loaded_at=now,
        )
        Pallet.objects.create(
            pallet_number="PLT-S2",
            barcode="BC-S2",
            product_name="Valves",
            quantity=20,
            location=b2,
            loaded_at=now,
        )

        self._auth(self.admin_user)
        url = reverse("analytics-summary")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["total_capacity"], 24)
        self.assertEqual(response.data["occupied_count"], 2)
        self.assertEqual(response.data["free_count"], 22)
        # 2 / 24 * 100 = 8.33
        self.assertEqual(response.data["occupancy_percentage"], 8.33)

    def test_summary_excludes_unloaded_pallets(self):
        b1 = StorageLocation.objects.get(code="B1")
        now = timezone.now()

        Pallet.objects.create(
            pallet_number="PLT-UNLOADED",
            barcode="BC-UNLOADED",
            product_name="Past Item",
            quantity=5,
            location=None,
            loaded_at=now - datetime.timedelta(days=2),
            unloaded_at=now - datetime.timedelta(days=1),
        )

        self._auth(self.auditor_user)
        url = reverse("analytics-summary")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["occupied_count"], 0)
        self.assertEqual(response.data["free_count"], 24)

    def test_summary_permissions(self):
        url = reverse("analytics-summary")

        # Admin allowed
        self._auth(self.admin_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        # Auditor allowed
        self._auth(self.auditor_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        # Technician forbidden
        self._auth(self.tech_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        # Anonymous unauthorized
        self.client.credentials()
        self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Inactive unauthorized
        self._auth(self.inactive_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)


class AnalyticsHistoryAPITests(AnalyticsAPITestBase):
    def test_history_structure_and_dates(self):
        self._auth(self.auditor_user)
        url = reverse("analytics-history")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["days"], 7)
        self.assertEqual(response.data["timezone"], "Asia/Kolkata")

        history = response.data["history"]
        self.assertEqual(len(history), 7)

        # Verify strictly ascending consecutive dates ending today
        tz = ZoneInfo("Asia/Kolkata")
        today = timezone.now().astimezone(tz).date()
        expected_dates = [
            (today - datetime.timedelta(days=offset)).isoformat()
            for offset in reversed(range(7))
        ]
        actual_dates = [entry["date"] for entry in history]
        self.assertEqual(actual_dates, expected_dates)

    def test_history_today_matches_summary(self):
        b1 = StorageLocation.objects.get(code="B1")
        now = timezone.now()
        Pallet.objects.create(
            pallet_number="PLT-TODAY",
            barcode="BC-TODAY",
            product_name="Active Item",
            quantity=10,
            location=b1,
            loaded_at=now,
        )

        self._auth(self.admin_user)
        summary_resp = self.client.get(reverse("analytics-summary"))
        history_resp = self.client.get(reverse("analytics-history"))

        self.assertEqual(summary_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(history_resp.status_code, status.HTTP_200_OK)

        today_history = history_resp.data["history"][-1]
        self.assertEqual(today_history["occupied_count"], summary_resp.data["occupied_count"])
        self.assertEqual(today_history["free_count"], summary_resp.data["free_count"])
        self.assertEqual(today_history["occupancy_percentage"], summary_resp.data["occupancy_percentage"])

    def test_history_historical_unloaded_pallets(self):
        tz = ZoneInfo("Asia/Kolkata")
        today = timezone.now().astimezone(tz).date()

        # Pallet loaded 4 days ago, unloaded 2 days ago
        d4_noon = datetime.datetime.combine(today - datetime.timedelta(days=4), datetime.time(12, 0), tzinfo=tz)
        d2_noon = datetime.datetime.combine(today - datetime.timedelta(days=2), datetime.time(12, 0), tzinfo=tz)

        Pallet.objects.create(
            pallet_number="PLT-HIST",
            barcode="BC-HIST",
            product_name="Historical Pallet",
            quantity=50,
            location=None,
            loaded_at=d4_noon,
            unloaded_at=d2_noon,
        )

        self._auth(self.auditor_user)
        history_resp = self.client.get(reverse("analytics-history"))
        self.assertEqual(history_resp.status_code, status.HTTP_200_OK)

        hist = {item["date"]: item["occupied_count"] for item in history_resp.data["history"]}

        d4_str = (today - datetime.timedelta(days=4)).isoformat()
        d3_str = (today - datetime.timedelta(days=3)).isoformat()
        d2_str = (today - datetime.timedelta(days=2)).isoformat()
        d1_str = (today - datetime.timedelta(days=1)).isoformat()
        d0_str = today.isoformat()

        # At end of day 4: occupied
        self.assertEqual(hist[d4_str], 1)
        # At end of day 3: occupied
        self.assertEqual(hist[d3_str], 1)
        # At end of day 2 (cutoff is d2 + 1 at 00:00, pallet unloaded at d2 12:00): unloaded, so 0
        self.assertEqual(hist[d2_str], 0)
        # At end of day 1: 0
        self.assertEqual(hist[d1_str], 0)
        # Today: 0
        self.assertEqual(hist[d0_str], 0)

    def test_history_permissions(self):
        url = reverse("analytics-history")

        # Admin allowed
        self._auth(self.admin_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        # Auditor allowed
        self._auth(self.auditor_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        # Technician forbidden
        self._auth(self.tech_user)
        self.assertEqual(self.client.get(url).status_code, status.HTTP_403_FORBIDDEN)

        # Anonymous unauthorized
        self.client.credentials()
        self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)
