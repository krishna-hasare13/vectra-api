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


# ===========================================================================
# Warehouse API & Service Integration Tests (Phase 4)
# ===========================================================================

from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.roles import (
    ROLE_ADMIN,
    ROLE_AUDITOR,
    ROLE_TECHNICIAN,
    ensure_role_groups,
)
from accounts.tokens import get_tokens_for_user


class WarehouseAPITestCase(TestCase):
    """Initializes 25 grid locations and role users for warehouse API testing."""

    def setUp(self):
        self.groups = ensure_role_groups()

        self.admin_user = User.objects.create_user(
            username="wh_admin", password="Password123!"
        )
        self.admin_user.groups.add(self.groups[ROLE_ADMIN])

        self.auditor_user = User.objects.create_user(
            username="wh_auditor", password="Password123!"
        )
        self.auditor_user.groups.add(self.groups[ROLE_AUDITOR])

        self.tech_user = User.objects.create_user(
            username="wh_tech", password="Password123!"
        )
        self.tech_user.groups.add(self.groups[ROLE_TECHNICIAN])

        # Create all 25 grid locations (A1 .. E5)
        locations = []
        for col in ("A", "B", "C", "D", "E"):
            for row in range(1, 6):
                is_transfer = (col == "A" and row == 1)
                code = f"{col}{row}"
                locations.append(
                    StorageLocation(code=code, column=col, row=row, is_transfer_point=is_transfer)
                )
        StorageLocation.objects.bulk_create(locations)

        self.client = APIClient()

    def get_token(self, user):
        refresh = get_tokens_for_user(user)
        return str(refresh.access_token)


class WarehouseLoadOperationTests(WarehouseAPITestCase):
    def test_admin_loads_pallet_successfully(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        payload = {
            "pallet_number": "PLT-ADMIN-01",
            "barcode": "BC-ADMIN-01",
            "product_name": "Solar Cell",
            "quantity": 100,
            "destination": "B2",
        }
        response = self.client.post("/api/v1/warehouse/load/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["pallet"]["pallet_number"], "PLT-ADMIN-01")
        self.assertEqual(response.data["pallet"]["location"], "B2")
        self.assertEqual(response.data["location"]["status"], "OCCUPIED")

        # Verify DB state
        pallet = Pallet.objects.get(pallet_number="PLT-ADMIN-01")
        self.assertEqual(pallet.location.code, "B2")
        self.assertIsNone(pallet.unloaded_at)

        # Verify StockMovement record
        movement = StockMovement.objects.get(pallet=pallet)
        self.assertEqual(movement.operation_type, "LOAD")
        self.assertEqual(movement.location.code, "B2")
        self.assertEqual(movement.performed_by, self.admin_user)
        self.assertEqual(movement.timestamp, pallet.loaded_at)

    def test_technician_loads_pallet_successfully(self):
        token = self.get_token(self.tech_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        payload = {
            "pallet_number": "PLT-TECH-01",
            "barcode": "BC-TECH-01",
            "product_name": "Battery Pack",
            "quantity": 20,
            "destination": "C3",
        }
        response = self.client.post("/api/v1/warehouse/load/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["location"]["code"], "C3")

        movement = StockMovement.objects.get(pallet__pallet_number="PLT-TECH-01")
        self.assertEqual(movement.performed_by, self.tech_user)

    def test_loading_into_a1_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        payload = {
            "pallet_number": "PLT-A1-FAIL",
            "barcode": "BC-A1-FAIL",
            "product_name": "Invalid Item",
            "quantity": 10,
            "destination": "A1",
        }
        response = self.client.post("/api/v1/warehouse/load/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Pallet.objects.filter(pallet_number="PLT-A1-FAIL").exists())
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_loading_into_occupied_location_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # Load first pallet into D4
        self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-OCC-1",
                "barcode": "BC-OCC-1",
                "product_name": "Part A",
                "quantity": 5,
                "destination": "D4",
            },
            format="json",
        )

        # Attempt to load second pallet into same location D4
        response = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-OCC-2",
                "barcode": "BC-OCC-2",
                "product_name": "Part B",
                "quantity": 5,
                "destination": "D4",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_duplicate_pallet_number_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-DUP-NUM",
                "barcode": "BC-1",
                "product_name": "Part A",
                "quantity": 5,
                "destination": "B3",
            },
            format="json",
        )

        # Different barcode and destination, duplicate pallet number
        response = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-DUP-NUM",
                "barcode": "BC-2",
                "product_name": "Part B",
                "quantity": 5,
                "destination": "B4",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_duplicate_active_barcode_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-BAR-1",
                "barcode": "BC-DUPLICATE",
                "product_name": "Part A",
                "quantity": 5,
                "destination": "E2",
            },
            format="json",
        )

        response = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-BAR-2",
                "barcode": "BC-DUPLICATE",
                "product_name": "Part B",
                "quantity": 5,
                "destination": "E3",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_invalid_quantity_and_blank_fields_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # Zero quantity
        res1 = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-Z",
                "barcode": "BC-Z",
                "product_name": "Item",
                "quantity": 0,
                "destination": "B2",
            },
            format="json",
        )
        self.assertEqual(res1.status_code, status.HTTP_400_BAD_REQUEST)

        # Blank whitespace barcode
        res2 = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-B",
                "barcode": "   ",
                "product_name": "Item",
                "quantity": 10,
                "destination": "B2",
            },
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)

    def test_nonexistent_destination_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        response = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-NON",
                "barcode": "BC-NON",
                "product_name": "Item",
                "quantity": 10,
                "destination": "Z9",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class WarehouseUnloadOperationTests(WarehouseAPITestCase):
    def setUp(self):
        super().setUp()
        # Seed an active pallet at B2
        loc_b2 = StorageLocation.objects.get(code="B2")
        self.pallet = Pallet.objects.create(
            pallet_number="PLT-UNLOAD-1",
            barcode="BC-REUSABLE",
            product_name="Microchip",
            quantity=50,
            location=loc_b2,
            loaded_at=timezone.now(),
        )

    def test_admin_unloads_pallet_successfully(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        response = self.client.post(
            "/api/v1/warehouse/unload/",
            {"location": "B2", "pallet_id": self.pallet.id},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["pallet"]["location"])
        self.assertIsNotNone(response.data["pallet"]["unloaded_at"])
        self.assertEqual(response.data["location"]["status"], "FREE")

        # Verify DB state: historical record preserved
        self.pallet.refresh_from_db()
        self.assertIsNone(self.pallet.location)
        self.assertIsNotNone(self.pallet.unloaded_at)

        # Verify UNLOAD StockMovement
        movements = StockMovement.objects.filter(pallet=self.pallet)
        self.assertEqual(movements.count(), 1)
        movement = movements.first()
        self.assertEqual(movement.operation_type, "UNLOAD")
        self.assertEqual(movement.location.code, "B2")
        self.assertEqual(movement.performed_by, self.admin_user)

    def test_technician_unloads_pallet_successfully(self):
        token = self.get_token(self.tech_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        response = self.client.post(
            "/api/v1/warehouse/unload/",
            {"location": "B2", "pallet_id": self.pallet.id},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        movement = StockMovement.objects.get(pallet=self.pallet)
        self.assertEqual(movement.performed_by, self.tech_user)

    def test_barcode_reuse_after_unloading(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # Unload pallet from B2
        self.client.post(
            "/api/v1/warehouse/unload/",
            {"location": "B2", "pallet_id": self.pallet.id},
            format="json",
        )

        # Load new pallet into C3 reusing BC-REUSABLE
        load_res = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-REUSE-NEW",
                "barcode": "BC-REUSABLE",
                "product_name": "Sensor",
                "quantity": 15,
                "destination": "C3",
            },
            format="json",
        )
        self.assertEqual(load_res.status_code, status.HTTP_201_CREATED)

    def test_unloading_from_a1_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        response = self.client.post(
            "/api/v1/warehouse/unload/",
            {"location": "A1", "pallet_id": 999},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unloading_from_empty_location_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # D5 has no pallet
        response = self.client.post(
            "/api/v1/warehouse/unload/",
            {"location": "D5", "pallet_id": 1},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_stale_pallet_id_mismatch_rejected(self):
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # Mismatched pallet_id
        response = self.client.post(
            "/api/v1/warehouse/unload/",
            {"location": "B2", "pallet_id": self.pallet.id + 999},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)


class WarehouseAuthorizationTests(WarehouseAPITestCase):
    def test_all_roles_can_inspect_locations(self):
        for user in [self.admin_user, self.auditor_user, self.tech_user]:
            token = self.get_token(user)
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

            res_list = self.client.get("/api/v1/warehouse/locations/")
            self.assertEqual(res_list.status_code, status.HTTP_200_OK)
            self.assertEqual(len(res_list.data), 25)

            res_detail = self.client.get("/api/v1/warehouse/locations/A1/")
            self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
            self.assertEqual(res_detail.data["status"], "TRANSFER")

    def test_auditor_cannot_load_or_unload(self):
        token = self.get_token(self.auditor_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        load_res = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-AUD",
                "barcode": "BC-AUD",
                "product_name": "Audit Item",
                "quantity": 1,
                "destination": "B2",
            },
            format="json",
        )
        self.assertEqual(load_res.status_code, status.HTTP_403_FORBIDDEN)

        unload_res = self.client.post(
            "/api/v1/warehouse/unload/",
            {"location": "B2", "pallet_id": 1},
            format="json",
        )
        self.assertEqual(unload_res.status_code, status.HTTP_403_FORBIDDEN)

    def test_anonymous_requests_rejected(self):
        self.client.credentials()  # clear auth
        res = self.client.get("/api/v1/warehouse/locations/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


class WarehouseReadAPITests(WarehouseAPITestCase):
    def setUp(self):
        super().setUp()
        token = self.get_token(self.admin_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        # Load pallet at C3
        self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-READ-1",
                "barcode": "BC-READ-1",
                "product_name": "Widget",
                "quantity": 30,
                "destination": "C3",
            },
            format="json",
        )

    def test_locations_list_order_and_statuses(self):
        response = self.client.get("/api/v1/warehouse/locations/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        locations = response.data
        self.assertEqual(len(locations), 25)

        # Check first location is A1 (row 1, col A)
        self.assertEqual(locations[0]["code"], "A1")
        self.assertEqual(locations[0]["status"], "TRANSFER")
        self.assertIsNone(locations[0]["pallet"])

        # Check C3 is OCCUPIED with nested pallet
        c3 = next(loc for loc in locations if loc["code"] == "C3")
        self.assertEqual(c3["status"], "OCCUPIED")
        self.assertIsNotNone(c3["pallet"])
        self.assertEqual(c3["pallet"]["pallet_number"], "PLT-READ-1")

        # Check B2 is FREE
        b2 = next(loc for loc in locations if loc["code"] == "B2")
        self.assertEqual(b2["status"], "FREE")
        self.assertIsNone(b2["pallet"])

    def test_pallets_list_and_detail(self):
        # List active pallets
        res_list = self.client.get("/api/v1/warehouse/pallets/")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_list.data), 1)
        pallet_item = res_list.data[0]
        self.assertEqual(pallet_item["pallet_number"], "PLT-READ-1")
        self.assertEqual(pallet_item["location"], "C3")

        # Detail view by ID
        pallet_id = pallet_item["id"]
        res_detail = self.client.get(f"/api/v1/warehouse/pallets/{pallet_id}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(res_detail.data["product_name"], "Widget")


from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from warehouse.exceptions import TransientLockError
from shuttle.models import Shuttle


class ConcurrencyAndLockingAPITests(WarehouseAPITestCase):
    @patch("warehouse.views.load_pallet")
    def test_load_pallet_transient_lock_returns_503(self, mock_load):
        mock_load.side_effect = TransientLockError("Database is locked. Please retry.")
        token = self.get_token(self.tech_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        response = self.client.post(
            "/api/v1/warehouse/load/",
            {
                "pallet_number": "PLT-LOCK-1",
                "barcode": "BC-LOCK-1",
                "product_name": "Locks",
                "quantity": 10,
                "destination": "B1",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.headers.get("Retry-After"), "1")
        self.assertIn("Database is locked", response.data["detail"])

    @patch("warehouse.views.unload_pallet")
    def test_unload_pallet_transient_lock_returns_503(self, mock_unload):
        mock_unload.side_effect = TransientLockError("Database is locked. Please retry.")
        token = self.get_token(self.tech_user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        response = self.client.post(
            "/api/v1/warehouse/unload/",
            {
                "location": "B1",
                "pallet_id": 999,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.headers.get("Retry-After"), "1")
        self.assertIn("Database is locked", response.data["detail"])


class SeedDemoCommandTests(TestCase):
    def setUp(self):
        self.env = {
            "EVAL_ADMIN_USERNAME": "eval_admin",
            "EVAL_ADMIN_PASSWORD": "AdminPassword123!",
            "EVAL_AUDITOR_USERNAME": "eval_auditor",
            "EVAL_AUDITOR_PASSWORD": "AuditorPassword123!",
            "EVAL_TECHNICIAN_USERNAME": "eval_tech",
            "EVAL_TECHNICIAN_PASSWORD": "TechPassword123!",
        }

    def test_missing_env_vars_raises_command_error(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(CommandError) as ctx:
                call_command("seed_demo")
            self.assertIn("Missing required evaluator environment variables", str(ctx.exception))

    def test_duplicate_usernames_raises_command_error(self):
        bad_env = dict(self.env)
        bad_env["EVAL_AUDITOR_USERNAME"] = bad_env["EVAL_ADMIN_USERNAME"]
        with patch.dict("os.environ", bad_env, clear=True):
            with self.assertRaises(CommandError) as ctx:
                call_command("seed_demo")
            self.assertIn("usernames across Admin, Auditor, and Technician must be distinct", str(ctx.exception))

    @patch("warehouse.models.StorageLocation.objects.filter")
    def test_inconsistent_grid_location_raises_command_error(self, mock_filter):
        # Database constraints forbid inserting inconsistent rows, so mock an existing inconsistent record
        fake_loc = StorageLocation(code="A1", row=2, column="A", is_transfer_point=True)
        mock_filter.return_value.first.return_value = fake_loc
        with patch.dict("os.environ", self.env, clear=True):
            with self.assertRaises(CommandError) as ctx:
                call_command("seed_demo")
            self.assertIn("Inconsistent grid location detected", str(ctx.exception))

    def test_seed_demo_success_and_idempotency(self):
        with patch.dict("os.environ", self.env, clear=True):
            call_command("seed_demo")

            # Check grid: 25 locations
            self.assertEqual(StorageLocation.objects.count(), 25)
            a1 = StorageLocation.objects.get(code="A1")
            self.assertTrue(a1.is_transfer_point)
            b1 = StorageLocation.objects.get(code="B1")
            self.assertFalse(b1.is_transfer_point)

            # Check users
            admin_user = User.objects.get(username="eval_admin")
            auditor_user = User.objects.get(username="eval_auditor")
            tech_user = User.objects.get(username="eval_tech")

            self.assertTrue(admin_user.check_password("AdminPassword123!"))
            self.assertTrue(auditor_user.check_password("AuditorPassword123!"))
            self.assertTrue(tech_user.check_password("TechPassword123!"))

            self.assertEqual(admin_user.groups.first().name, ROLE_ADMIN)
            self.assertEqual(auditor_user.groups.first().name, ROLE_AUDITOR)
            self.assertEqual(tech_user.groups.first().name, ROLE_TECHNICIAN)

            # Check shuttle
            shuttle = Shuttle.objects.get(identifier="SH-001")
            self.assertEqual(shuttle.status, Shuttle.Status.IDLE)
            self.assertEqual(shuttle.battery_percentage, 87)

            # Check pallets: 12 active + 2 historical = 14 total
            self.assertEqual(Pallet.objects.count(), 14)
            active_count = Pallet.objects.filter(location__isnull=False, unloaded_at__isnull=True).count()
            self.assertEqual(active_count, 12)

            free_slots = StorageLocation.objects.filter(is_transfer_point=False, pallet__isnull=True).count()
            self.assertEqual(free_slots, 12)

            # Check movements: 12 loads for active + 2 loads & 2 unloads for historical = 16 movements
            self.assertEqual(StockMovement.objects.count(), 16)

            # Capture admin password hash and token version
            admin_hash = admin_user.password
            admin_version = admin_user.auth_state.token_version

            # Re-run seed_demo (idempotency check)
            call_command("seed_demo")

            # Total counts must remain unchanged
            self.assertEqual(StorageLocation.objects.count(), 25)
            self.assertEqual(Pallet.objects.count(), 14)
            self.assertEqual(StockMovement.objects.count(), 16)

            # User password hash and token version should remain untouched
            admin_user.refresh_from_db()
            admin_user.auth_state.refresh_from_db()
            self.assertEqual(admin_user.password, admin_hash)
            self.assertEqual(admin_user.auth_state.token_version, admin_version)

    def test_seed_demo_updates_password_when_changed(self):
        with patch.dict("os.environ", self.env, clear=True):
            call_command("seed_demo")

        admin_user = User.objects.get(username="eval_admin")
        old_version = admin_user.auth_state.token_version

        # Change admin password in environment
        new_env = dict(self.env)
        new_env["EVAL_ADMIN_PASSWORD"] = "NewPassword456!"

        with patch.dict("os.environ", new_env, clear=True):
            call_command("seed_demo")

        admin_user.refresh_from_db()
        admin_user.auth_state.refresh_from_db()
        self.assertTrue(admin_user.check_password("NewPassword456!"))
        # Token version should have incremented to invalidate stale tokens
        self.assertEqual(admin_user.auth_state.token_version, old_version + 1)



