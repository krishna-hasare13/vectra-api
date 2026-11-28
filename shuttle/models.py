"""
Shuttle domain model for VECTRA.

The warehouse has one physical shuttle (SH-001), created by the seed command.
No battery simulation, hardware communication or movement animation is
implemented here — only the persistent state record.
"""

from django.core.exceptions import ValidationError
from django.db import models


class Shuttle(models.Model):
    """
    Persistent state record for a physical warehouse shuttle unit.

    Battery range [0, 100] is enforced at both the Python validation layer
    and the database (CheckConstraint).  Status is an enum-style choice field
    with a DB-level constraint for defence-in-depth.
    """

    class Status(models.TextChoices):
        IDLE = "IDLE", "Idle"
        BUSY = "BUSY", "Busy"
        OFFLINE = "OFFLINE", "Offline"
        ERROR = "ERROR", "Error"

    identifier = models.CharField(max_length=20, unique=True)
    status = models.CharField(
        max_length=7,
        choices=Status.choices,
        default=Status.IDLE,
    )
    battery_percentage = models.PositiveSmallIntegerField(default=100)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(battery_percentage__gte=0, battery_percentage__lte=100),
                name="shuttle_shuttle_battery_0_to_100",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["IDLE", "BUSY", "OFFLINE", "ERROR"]),
                name="shuttle_shuttle_status_valid",
            ),
        ]

    def clean(self):
        errors = {}
        if self.battery_percentage is not None:
            if not (0 <= self.battery_percentage <= 100):
                errors["battery_percentage"] = (
                    "Battery percentage must be between 0 and 100."
                )
        if self.status not in self.Status.values:
            errors["status"] = (
                f"Status must be one of: {', '.join(self.Status.values)}."
            )
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.identifier} [{self.status}] {self.battery_percentage}%"
