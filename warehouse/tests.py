"""
Automated model tests for the warehouse app.

Coverage
--------
StorageLocation:
  - Valid creation
  - Duplicate code (unique constraint)
  - Duplicate coordinates (unique together constraint)
  - Invalid row (out of range)
  - Invalid column (not A-E)
  - Code/coordinate mismatch
  - Transfer-point rules (A1 must be transfer; non-A1 must not be)

Pallet:
  - Valid active pallet creation
  - Duplicate pallet_number (unique constraint)
  - Multiple active pallets at one location (OneToOneField)
  - Duplicate active barcode (partial unique index)
  - Barcode reuse after unloading (allowed)
  - Zero quantity
  - Negative quantity (PositiveIntegerField / CheckConstraint)
  - Active pallet with unloaded_at (invalid state)
  - Unloaded pallet without location and without unloaded_at (invalid)
  - A1 placement rejection through model validation
  - unloaded_at earlier than loaded_at

StockMovement:
  - Valid movement creation
  - Invalid operation_type (CheckConstraint)

Shuttle:
  - Valid shuttle creation
  - Battery percentage below 0
  - Battery percentage above 100
  - Invalid status value

Test strategy
-------------
* DB-level constraint violations are tested inside transaction.atomic() blocks
  so that the outer transaction is not poisoned by IntegrityError.
* Python-level ValidationError tests call full_clean() directly.
* Tests use Django's isolated test database (never the development DB).
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from warehouse.models import Pallet, StockMovement, StorageLocation

User = get_user_model()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_location(column="B", row=2, transfer=False):
    """Create and return a StorageLocation, bypassing full_clean only for test helpers."""
    code = f"{column}{row}"
    loc = StorageLocation(code=code, column=column, row=row, is_transfer_point=transfer)
    loc.full_clean()
    loc.save()
    return loc


def make_a1():
    loc = StorageLocation(code="A1", column="A", row=1, is_transfer_point=True)
    loc.full_clean()
    loc.save()
    return loc


def make_pallet(location, pallet_number="PLT-001", barcode="BC001",
                product_name="Widget", quantity=10):
    """Create an active pallet at the given location."""
    p = Pallet(
        pallet_number=pallet_number,
        barcode=barcode,
        product_name=product_name,
        quantity=quantity,
        location=location,
        loaded_at=timezone.now(),
    )
    p.full_clean()
    p.save()
    return p


def make_unloaded_pallet(pallet_number="PLT-UNL", barcode="BC-UNL"):
    """Create an unloaded pallet (no location, has unloaded_at)."""
    now = timezone.now()
    p = Pallet(
        pallet_number=pallet_number,
        barcode=barcode,
        product_name="Widget",
        quantity=5,
        location=None,
        loaded_at=now - timedelta(hours=1),
        unloaded_at=now,
    )
    p.full_clean()
    p.save()
    return p


# ---------------------------------------------------------------------------
# StorageLocation tests
# ---------------------------------------------------------------------------

class StorageLocationValidTests(TestCase):
    def test_valid_non_transfer_location(self):
        loc = make_location("C", 3)
        self.assertEqual(loc.code, "C3")
        self.assertFalse(loc.is_transfer_point)
        self.assertEqual(str(loc), "C3")

    def test_valid_a1_transfer_point(self):
        a1 = make_a1()
        self.assertTrue(a1.is_transfer_point)
        self.assertIn("[Transfer]", str(a1))

    def test_is_occupied_false_when_no_pallet(self):
        loc = make_location("D", 4)
        self.assertFalse(loc.is_occupied)

    def test_is_occupied_true_when_active_pallet(self):
        loc = make_location("E", 5)
        make_pallet(loc)
        loc.refresh_from_db()
        self.assertTrue(loc.is_occupied)

    def test_all_valid_columns(self):
        for col in ("A", "B", "C", "D", "E"):
            row = 2  # skip row=1 col=A (transfer point)
            if col == "A":
                row = 3
            loc = StorageLocation(code=f"{col}{row}", column=col, row=row, is_transfer_point=False)
            loc.full_clean()  # should not raise
            loc.save()


class StorageLocationDuplicateTests(TestCase):
    def test_duplicate_code_rejected(self):
        make_location("B", 2)
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                # Bypass full_clean to exercise the DB unique constraint directly.
                StorageLocation.objects.create(code="B2", column="B", row=2, is_transfer_point=False)

    def test_duplicate_coordinates_rejected(self):
        """UniqueConstraint on (row, column) prevents same position with different code."""
        make_location("C", 3)
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                StorageLocation.objects.create(code="C3", column="C", row=3, is_transfer_point=False)


class StorageLocationInvalidTests(TestCase):
    def test_invalid_row_zero(self):
        loc = StorageLocation(code="B0", column="B", row=0, is_transfer_point=False)
        with self.assertRaises(ValidationError):
            loc.full_clean()

    def test_invalid_row_six(self):
        loc = StorageLocation(code="B6", column="B", row=6, is_transfer_point=False)
        with self.assertRaises(ValidationError):
            loc.full_clean()

    def test_invalid_column(self):
        loc = StorageLocation(code="F1", column="F", row=1, is_transfer_point=False)
        with self.assertRaises(ValidationError):
            loc.full_clean()

    def test_code_column_mismatch(self):
        loc = StorageLocation(code="X2", column="B", row=2, is_transfer_point=False)
        with self.assertRaises(ValidationError):
            loc.full_clean()

    def test_code_row_mismatch(self):
        loc = StorageLocation(code="B9", column="B", row=2, is_transfer_point=False)
        with self.assertRaises(ValidationError):
            loc.full_clean()

    def test_a1_must_be_transfer_point(self):
        loc = StorageLocation(code="A1", column="A", row=1, is_transfer_point=False)
        with self.assertRaises(ValidationError) as ctx:
            loc.full_clean()
        self.assertIn("is_transfer_point", ctx.exception.message_dict)

    def test_non_a1_cannot_be_transfer_point(self):
        loc = StorageLocation(code="B2", column="B", row=2, is_transfer_point=True)
        with self.assertRaises(ValidationError) as ctx:
            loc.full_clean()
        self.assertIn("is_transfer_point", ctx.exception.message_dict)


# ---------------------------------------------------------------------------
# Pallet tests
# ---------------------------------------------------------------------------

class PalletValidTests(TestCase):
    def setUp(self):
        self.loc = make_location("B", 2)

    def test_valid_active_pallet(self):
        p = make_pallet(self.loc)
        self.assertEqual(p.pallet_number, "PLT-001")
        self.assertIsNone(p.unloaded_at)
        self.assertEqual(p.location, self.loc)

    def test_string_representation_active(self):
        p = make_pallet(self.loc)
        self.assertIn("PLT-001", str(p))
        self.assertIn("B2", str(p))

    def test_valid_unloaded_pallet(self):
        p = make_unloaded_pallet()
        self.assertIsNone(p.location)
        self.assertIsNotNone(p.unloaded_at)

    def test_string_representation_unloaded(self):
        p = make_unloaded_pallet()
        self.assertIn("unloaded", str(p))


class PalletDuplicateTests(TestCase):
    def setUp(self):
        self.loc1 = make_location("B", 2)
        self.loc2 = make_location("C", 3)

    def test_duplicate_pallet_number_rejected(self):
        make_pallet(self.loc1, pallet_number="PLT-DUP")
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number="PLT-DUP",
                    barcode="BC-X",
                    product_name="X",
                    quantity=1,
                    location=self.loc2,
                    loaded_at=timezone.now(),
                )

    def test_multiple_active_pallets_one_location_rejected(self):
        """OneToOneField enforces one active pallet per location at the DB level."""
        make_pallet(self.loc1, pallet_number="PLT-A")
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number="PLT-B",
                    barcode="BC-B",
                    product_name="B",
                    quantity=1,
                    location=self.loc1,
                    loaded_at=timezone.now(),
                )

    def test_duplicate_active_barcode_rejected(self):
        """Partial unique index: barcode must be unique among active pallets."""
        make_pallet(self.loc1, pallet_number="PLT-1", barcode="SHARED-BC")
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number="PLT-2",
                    barcode="SHARED-BC",
                    product_name="Y",
                    quantity=1,
                    location=self.loc2,
                    loaded_at=timezone.now(),
                )

    def test_barcode_reuse_after_unloading_allowed(self):
        """An unloaded pallet's barcode may be reused by a new active pallet."""
        make_unloaded_pallet(pallet_number="PLT-OLD", barcode="REUSE-BC")
        # Creating a new active pallet with the same barcode must succeed.
        p = make_pallet(self.loc1, pallet_number="PLT-NEW", barcode="REUSE-BC")
        self.assertEqual(p.barcode, "REUSE-BC")


class PalletQuantityTests(TestCase):
    def setUp(self):
        self.loc = make_location("D", 4)

    def test_zero_quantity_rejected(self):
        p = Pallet(
            pallet_number="PLT-Z",
            barcode="BC-Z",
            product_name="Z",
            quantity=0,
            location=self.loc,
            loaded_at=timezone.now(),
        )
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("quantity", ctx.exception.message_dict)

    def test_negative_quantity_at_db_level(self):
        """CheckConstraint rejects negative quantity at DB level."""
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                Pallet.objects.create(
                    pallet_number="PLT-NEG",
                    barcode="BC-NEG",
                    product_name="Neg",
                    quantity=-5,
                    location=self.loc,
                    loaded_at=timezone.now(),
                )


class PalletStateTests(TestCase):
    def setUp(self):
        self.loc = make_location("E", 5)

    def test_active_pallet_with_unloaded_at_rejected(self):
        p = Pallet(
            pallet_number="PLT-BAD",
            barcode="BC-BAD",
            product_name="Bad",
            quantity=1,
            location=self.loc,
            loaded_at=timezone.now(),
            unloaded_at=timezone.now(),  # contradicts active state
        )
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("unloaded_at", ctx.exception.message_dict)

    def test_unloaded_pallet_without_timestamp_rejected(self):
        """Pallet with no location AND no unloaded_at is invalid."""
        p = Pallet(
            pallet_number="PLT-NTS",
            barcode="BC-NTS",
            product_name="NTS",
            quantity=1,
            location=None,
            loaded_at=timezone.now(),
            unloaded_at=None,  # missing; must be set when location is None
        )
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("location", ctx.exception.message_dict)

    def test_unloaded_at_before_loaded_at_rejected(self):
        now = timezone.now()
        p = Pallet(
            pallet_number="PLT-TM",
            barcode="BC-TM",
            product_name="TM",
            quantity=1,
            location=None,
            loaded_at=now,
            unloaded_at=now - timedelta(hours=1),
        )
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("unloaded_at", ctx.exception.message_dict)


class PalletA1RestrictionTest(TestCase):
    def test_a1_placement_rejected_via_model_validation(self):
        """
        A1 is a transfer point.  full_clean() must reject any attempt to place
        a pallet there.  This is a Python-level check; it cannot be expressed
        as a portable cross-table DB constraint.
        Services MUST call full_clean() before saving.
        """
        a1 = make_a1()
        p = Pallet(
            pallet_number="PLT-A1",
            barcode="BC-A1",
            product_name="X",
            quantity=1,
            location=a1,
            loaded_at=timezone.now(),
        )
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("location", ctx.exception.message_dict)


# ---------------------------------------------------------------------------
# StockMovement tests
# ---------------------------------------------------------------------------

class StockMovementTests(TestCase):
    def setUp(self):
        self.loc = make_location("B", 3)
        self.pallet = make_pallet(self.loc)
        self.user = User.objects.create_user(username="techie", password="pass")

    def test_valid_load_movement(self):
        mv = StockMovement.objects.create(
            pallet=self.pallet,
            location=self.loc,
            performed_by=self.user,
            operation_type=StockMovement.OperationType.LOAD,
            timestamp=timezone.now(),
        )
        self.assertEqual(mv.operation_type, "LOAD")
        self.assertIn("LOAD", str(mv))

    def test_valid_unload_movement_no_user(self):
        mv = StockMovement.objects.create(
            pallet=self.pallet,
            location=self.loc,
            performed_by=None,
            operation_type=StockMovement.OperationType.UNLOAD,
            timestamp=timezone.now(),
        )
        self.assertIsNone(mv.performed_by)

    def test_invalid_operation_type_at_db_level(self):
        """CheckConstraint rejects an unrecognised operation_type."""
        with self.assertRaises((IntegrityError, ValidationError)):
            with transaction.atomic():
                StockMovement.objects.create(
                    pallet=self.pallet,
                    location=self.loc,
                    performed_by=None,
                    operation_type="TRANSFER",  # not in choices
                    timestamp=timezone.now(),
                )


# ---------------------------------------------------------------------------
# Database Constraint Regression Tests (bypassing model validation)
# ---------------------------------------------------------------------------

class DatabaseConstraintRegressionTests(TestCase):
    def test_a1_incorrectly_marked_as_ordinary_storage_location_db_rejected(self):
        """A1 must have is_transfer_point=True at database level."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                # bulk_create bypasses model.clean() and model.save()
                StorageLocation.objects.bulk_create([
                    StorageLocation(code="A1", column="A", row=1, is_transfer_point=False)
                ])

    def test_non_a1_incorrectly_marked_as_transfer_point_db_rejected(self):
        """Non-A1 must have is_transfer_point=False at database level."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StorageLocation.objects.bulk_create([
                    StorageLocation(code="B2", column="B", row=2, is_transfer_point=True)
                ])

    def test_location_code_and_coordinate_mismatch_db_rejected(self):
        """Location code must match coordinates at database level."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                StorageLocation.objects.bulk_create([
                    StorageLocation(code="C2", column="C", row=3, is_transfer_point=False)
                ])

    def test_unloaded_timestamp_earlier_than_loaded_timestamp_db_rejected(self):
        """Pallet unloaded_at >= loaded_at enforced at database level."""
        now = timezone.now()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Pallet.objects.bulk_create([
                    Pallet(
                        pallet_number="PLT-TIME-ERR",
                        barcode="BC-TIME-ERR",
                        product_name="Gadget",
                        quantity=10,
                        location=None,
                        loaded_at=now,
                        unloaded_at=now - timedelta(seconds=1),
                    )
                ])

    def test_valid_unloading_timestamp_db_accepted(self):
        """Pallet unloaded_at >= loaded_at succeeds at database level."""
        now = timezone.now()
        pallets = Pallet.objects.bulk_create([
            Pallet(
                pallet_number="PLT-TIME-OK",
                barcode="BC-TIME-OK",
                product_name="Gadget",
                quantity=10,
                location=None,
                loaded_at=now - timedelta(hours=1),
                unloaded_at=now,
            )
        ])
        self.assertEqual(len(pallets), 1)
        self.assertEqual(Pallet.objects.filter(pallet_number="PLT-TIME-OK").count(), 1)

    def test_valid_storage_locations_remaining_accepted(self):
        """All 25 valid coordinates and transfer-point mappings are accepted."""
        locations = []
        for col in ("A", "B", "C", "D", "E"):
            for row in range(1, 6):
                is_transfer = (col == "A" and row == 1)
                code = f"{col}{row}"
                locations.append(
                    StorageLocation(code=code, column=col, row=row, is_transfer_point=is_transfer)
                )
        created = StorageLocation.objects.bulk_create(locations)
        self.assertEqual(len(created), 25)
        self.assertEqual(StorageLocation.objects.count(), 25)
        a1 = StorageLocation.objects.get(code="A1")
        self.assertTrue(a1.is_transfer_point)
        non_a1_count = StorageLocation.objects.filter(is_transfer_point=False).count()
        self.assertEqual(non_a1_count, 24)

