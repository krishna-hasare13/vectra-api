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
