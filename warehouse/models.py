"""
Warehouse domain models for VECTRA.

Design decisions
----------------
* StorageLocation is a fixed grid of 25 positions (rows 1-5, columns A-E).
  The seed command will populate them; models only enforce the rules.
* Pallet.location is a OneToOneField (nullable) — enforces one-pallet-per-slot
  at the database level for free.
* Barcode uniqueness among active pallets is a partial unique index (WHERE
  unloaded_at IS NULL).  SQLite supports partial indexes since 3.8.9.
* StockMovement is append-only. Services must create rows explicitly inside
  atomic transactions — no signals are used.
* Django's Model.save() does NOT call full_clean() automatically.
  Services and serialisers MUST call full_clean() (or validate_constraints())
  before saving when they rely on Python-level validation.

Transfer-point restriction (A1 pallet placement):
  Placing a persistent pallet at A1 is rejected by Pallet.clean().
  This is a cross-table check (requires reading StorageLocation.is_transfer_point
  from the Pallet row) and cannot be expressed as a portable single-table
  CheckConstraint.  Future warehouse services MUST call pallet.full_clean()
  before pallet.save() to enforce this restriction.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F
from django.utils import timezone


# ---------------------------------------------------------------------------
# StorageLocation
# ---------------------------------------------------------------------------

VALID_COLUMNS = ("A", "B", "C", "D", "E")
VALID_ROWS = (1, 2, 3, 4, 5)


class StorageLocation(models.Model):
    """
    One of the 25 fixed grid positions in the warehouse (A1 … E5).

    code  = column + str(row), e.g. "A1", "C3".
    A1 is the sole transfer point; it cannot hold a persistent pallet.

    Occupancy is derived from the pallet reverse relation; there is no
    stored is_occupied flag.
    """

    code = models.CharField(max_length=2, unique=True)
    row = models.PositiveSmallIntegerField()
    column = models.CharField(max_length=1)
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]
        constraints = [
            # Enforce valid row range at DB level.
            models.CheckConstraint(
                condition=models.Q(row__gte=1, row__lte=5),
                name="warehouse_storagelocation_row_1_to_5",
            ),
            # Enforce valid column at DB level.
            models.CheckConstraint(
                condition=models.Q(column__in=VALID_COLUMNS),
                name="warehouse_storagelocation_column_a_to_e",
            ),
            # Prevent duplicate (row, column) coordinates independently of code.
            models.UniqueConstraint(
                fields=["row", "column"],
                name="warehouse_storagelocation_unique_coordinates",
            ),
            # Bidirectional transfer point constraint:
            # A1 must have is_transfer_point=True; all other locations must have is_transfer_point=False.
            models.CheckConstraint(
                condition=(
                    models.Q(column="A", row=1, is_transfer_point=True)
                    | (
                        ~models.Q(column="A", row=1)
                        & models.Q(is_transfer_point=False)
                    )
                ),
                name="warehouse_storagelocation_transfer_point_bidirectional",
            ),
            # Enforce that code strictly matches column + row across all 25 valid coordinates.
            models.CheckConstraint(
                condition=(
                    models.Q(column="A", row=1, code="A1")
                    | models.Q(column="A", row=2, code="A2")
                    | models.Q(column="A", row=3, code="A3")
                    | models.Q(column="A", row=4, code="A4")
                    | models.Q(column="A", row=5, code="A5")
                    | models.Q(column="B", row=1, code="B1")
                    | models.Q(column="B", row=2, code="B2")
                    | models.Q(column="B", row=3, code="B3")
                    | models.Q(column="B", row=4, code="B4")
                    | models.Q(column="B", row=5, code="B5")
                    | models.Q(column="C", row=1, code="C1")
                    | models.Q(column="C", row=2, code="C2")
                    | models.Q(column="C", row=3, code="C3")
                    | models.Q(column="C", row=4, code="C4")
                    | models.Q(column="C", row=5, code="C5")
                    | models.Q(column="D", row=1, code="D1")
                    | models.Q(column="D", row=2, code="D2")
                    | models.Q(column="D", row=3, code="D3")
                    | models.Q(column="D", row=4, code="D4")
                    | models.Q(column="D", row=5, code="D5")
                    | models.Q(column="E", row=1, code="E1")
                    | models.Q(column="E", row=2, code="E2")
                    | models.Q(column="E", row=3, code="E3")
                    | models.Q(column="E", row=4, code="E4")
                    | models.Q(column="E", row=5, code="E5")
                ),
                name="warehouse_storagelocation_code_matches_coordinates",
            ),
        ]

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def clean(self):
        errors = {}

        # Validate column.
        if self.column not in VALID_COLUMNS:
            errors["column"] = f"Column must be one of {VALID_COLUMNS}."

        # Validate row.
        if self.row not in VALID_ROWS:
            errors["row"] = f"Row must be one of {VALID_ROWS}."

        if not errors:
            # Code must equal column + str(row).
            expected_code = f"{self.column}{self.row}"
            if self.code != expected_code:
                errors["code"] = (
                    f"Code must equal column + row: expected '{expected_code}', "
                    f"got '{self.code}'."
                )

            # A1 must be the transfer point; non-A1 must not be.
            is_a1 = self.column == "A" and self.row == 1
            if is_a1 and not self.is_transfer_point:
                errors["is_transfer_point"] = "A1 must be marked as a transfer point."
            if not is_a1 and self.is_transfer_point:
                errors["is_transfer_point"] = (
                    "Only A1 may be marked as a transfer point."
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def is_occupied(self) -> bool:
        """True when an active (not unloaded) pallet is in this location."""
        return hasattr(self, "pallet") and self.pallet.unloaded_at is None

    def __str__(self) -> str:
        marker = " [Transfer]" if self.is_transfer_point else ""
        return f"{self.code}{marker}"


# ---------------------------------------------------------------------------
# Pallet
# ---------------------------------------------------------------------------

class Pallet(models.Model):
    """
    A physical pallet tracked by the warehouse system.

    Active pallet  : location is set, unloaded_at is NULL.
    Unloaded pallet: location is NULL, unloaded_at is set.

    One active pallet per location is enforced by the OneToOneField.
    Barcode uniqueness among active pallets uses a partial unique index
    (WHERE unloaded_at IS NULL).

    IMPORTANT — save() does not call full_clean() automatically.
    Services MUST call pallet.full_clean() before pallet.save() to trigger
    Python-level validation (e.g. the A1 restriction, state consistency).
    """

    pallet_number = models.CharField(max_length=50, unique=True)
    barcode = models.CharField(max_length=100)
    product_name = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    location = models.OneToOneField(
        StorageLocation,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="pallet",
    )
    loaded_at = models.DateTimeField(default=timezone.now)
    unloaded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # Quantity must be strictly positive.
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="warehouse_pallet_quantity_positive",
            ),
            # Active pallets (unloaded_at IS NULL) must have a location.
            # Unloaded pallets must NOT have a location.
            # Portable form using Q objects — evaluated per-row:
            models.CheckConstraint(
                condition=(
                    # Active: has location, no unloaded_at
                    models.Q(location__isnull=False, unloaded_at__isnull=True)
                    # Unloaded: no location, has unloaded_at
                    | models.Q(location__isnull=True, unloaded_at__isnull=False)
                ),
                name="warehouse_pallet_state_consistency",
            ),
            # Unloaded timestamp must be greater than or equal to loaded_at timestamp
            models.CheckConstraint(
                condition=models.Q(unloaded_at__isnull=True) | models.Q(unloaded_at__gte=F("loaded_at")),
                name="warehouse_pallet_unloaded_after_loaded",
            ),
            # Partial unique constraint: barcode unique among active pallets only.
            # Maps to a partial unique index on SQLite and PostgreSQL.
            # Barcode reuse is permitted after a pallet is unloaded.
            models.UniqueConstraint(
                fields=["barcode"],
                condition=models.Q(unloaded_at__isnull=True),
                name="warehouse_pallet_barcode_unique_active",
            ),
        ]
        indexes = [
            # No additional indexes needed; pallet_number and location are
            # already indexed by their unique / OneToOneField constraints.
        ]

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def clean(self):
        errors = {}

        # Quantity must be > 0 (belt-and-suspenders; DB constraint also covers it).
        if self.quantity is not None and self.quantity <= 0:
            errors["quantity"] = "Quantity must be greater than zero."

        # State consistency.
        active = self.location_id is not None
        unloaded = self.unloaded_at is not None

        if active and unloaded:
            errors["unloaded_at"] = (
                "An active pallet cannot have an unloaded_at timestamp."
            )
        if not active and not unloaded:
            errors["location"] = (
                "A pallet without a location must have an unloaded_at timestamp."
            )

        # unloaded_at cannot precede loaded_at.
        if self.loaded_at and self.unloaded_at:
            if self.unloaded_at < self.loaded_at:
                errors["unloaded_at"] = (
                    "unloaded_at cannot be earlier than loaded_at."
                )

        # A1 restriction — cannot hold a persistent pallet.
        # NOTE: This is a cross-table check and cannot be expressed as a
        # portable DB constraint.  Services MUST call full_clean() before save().
        if self.location_id is not None:
            try:
                loc = self.location
            except StorageLocation.DoesNotExist:
                loc = None
            if loc is not None and loc.is_transfer_point:
                errors["location"] = (
                    "A1 is a transfer point and cannot hold a persistent pallet."
                )

        if errors:
            raise ValidationError(errors)

    # ------------------------------------------------------------------
    # String representation
    # ------------------------------------------------------------------

    def __str__(self) -> str:
        status = f"@ {self.location.code}" if self.location_id else "unloaded"
        return f"Pallet {self.pallet_number} ({status})"


# ---------------------------------------------------------------------------
# StockMovement
# ---------------------------------------------------------------------------

class StockMovement(models.Model):
    """
    Immutable audit record of a single LOAD or UNLOAD operation.

    Append-only by convention — services must never update or delete rows.
    Records must be created inside atomic transactions by the warehouse
    service layer, which is also responsible for updating Pallet state.

    Nullable performed_by allows synthetic/historical records without a
    real user account.
    """

    class OperationType(models.TextChoices):
        LOAD = "LOAD", "Load"
        UNLOAD = "UNLOAD", "Unload"

    pallet = models.ForeignKey(
        Pallet,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    location = models.ForeignKey(
        StorageLocation,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
    )
    operation_type = models.CharField(
        max_length=6,
        choices=OperationType.choices,
    )
    timestamp = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["timestamp"]
        indexes = [
            # Chronological queries are the primary access pattern.
            models.Index(fields=["timestamp"], name="wh_stockmovement_ts_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(operation_type__in=["LOAD", "UNLOAD"]),
                name="warehouse_stockmovement_operation_type_valid",
            ),
        ]

    def __str__(self) -> str:
        actor = self.performed_by.username if self.performed_by_id else "system"
        return (
            f"{self.operation_type} | Pallet {self.pallet_id} "
            f"@ {self.location_id} | {self.timestamp:%Y-%m-%d %H:%M} | {actor}"
        )
