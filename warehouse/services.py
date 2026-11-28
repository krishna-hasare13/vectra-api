"""
Warehouse domain services for loading and unloading pallets in VECTRA.

Separates stock mutation logic and transactional consistency from HTTP views and serializers.
"""

from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, OperationalError, transaction
from django.utils import timezone

from warehouse.exceptions import (
    InvalidLocationError,
    LocationEmptyError,
    LocationNotFoundError,
    LocationOccupiedError,
    PalletConflictError,
    StalePalletError,
    TransientLockError,
    WarehouseError,
)
from warehouse.models import Pallet, StockMovement, StorageLocation


def load_pallet(
    pallet_number: str,
    barcode: str,
    product_name: str,
    quantity: int,
    destination_code: str,
    operator=None,
):
    """
    Loads a new active pallet into a storage location.

    Executes within an atomic transaction:
      1. Validates destination location (must exist and not be A1).
      2. Validates destination is not occupied.
      3. Validates pallet uniqueness and constraints.
      4. Creates the Pallet.
      5. Creates the LOAD StockMovement.

    Raises domain exceptions mapped to appropriate HTTP status codes:
      - LocationNotFoundError (404)
      - InvalidLocationError (400)
      - LocationOccupiedError (409)
      - PalletConflictError (409)
      - WarehouseError / ValidationError (400)
    """
    # Clean string inputs
    pallet_number = pallet_number.strip() if pallet_number else ""
    barcode = barcode.strip() if barcode else ""
    product_name = product_name.strip() if product_name else ""
    destination_code = destination_code.strip().upper() if destination_code else ""

    if not pallet_number or not barcode or not product_name:
        raise WarehouseError("Pallet number, barcode, and product name must not be blank.")

    if not isinstance(quantity, int) or quantity <= 0:
        raise WarehouseError("Quantity must be a positive integer.")

    if destination_code == "A1":
        raise InvalidLocationError("A1 is a transfer point and cannot hold a persistent pallet.")

    op_time = timezone.now()

    try:
        with transaction.atomic():
            # Check destination location exists
            try:
                # Use select_for_update() if supported by the DB backend (e.g., PostgreSQL).
                # On SQLite, select_for_update() is a no-op, but the atomic block and unique constraints protect integrity.
                location = (
                    StorageLocation.objects.select_for_update()
                    .filter(code=destination_code)
                    .first()
                )
                if not location:
                    raise LocationNotFoundError(f"Storage location '{destination_code}' does not exist.")
            except DatabaseError as exc:
                if "select_for_update" in str(exc).lower():
                    location = StorageLocation.objects.filter(code=destination_code).first()
                    if not location:
                        raise LocationNotFoundError(f"Storage location '{destination_code}' does not exist.")
                else:
                    raise

            if location.is_transfer_point:
                raise InvalidLocationError("Cannot load pallet into a transfer point.")

            # Check if location is currently occupied
            active_pallet_at_loc = Pallet.objects.filter(
                location=location, unloaded_at__isnull=True
            ).exists()
            if active_pallet_at_loc or location.is_occupied:
                raise LocationOccupiedError(f"Storage location '{destination_code}' is already occupied.")

            # Check duplicate pallet number across all records
            if Pallet.objects.filter(pallet_number=pallet_number).exists():
                raise PalletConflictError(f"Pallet number '{pallet_number}' already exists.")

            # Check duplicate active barcode
            if Pallet.objects.filter(barcode=barcode, unloaded_at__isnull=True).exists():
                raise PalletConflictError(f"Active pallet with barcode '{barcode}' already exists.")

            # Instantiate and validate Pallet
            pallet = Pallet(
                pallet_number=pallet_number,
                barcode=barcode,
                product_name=product_name,
                quantity=quantity,
                location=location,
                loaded_at=op_time,
                unloaded_at=None,
            )
            pallet.full_clean()
            pallet.save()

            # Record single LOAD StockMovement
            StockMovement.objects.create(
                pallet=pallet,
                location=location,
                performed_by=operator,
                operation_type=StockMovement.OperationType.LOAD,
                timestamp=op_time,
            )

            return pallet, location

    except OperationalError as exc:
        err_msg = str(exc).lower()
        if "locked" in err_msg or "busy" in err_msg:
            raise TransientLockError("Database is temporarily locked. Please retry.") from exc
        raise WarehouseError("Database operational error during load operation.") from exc
    except IntegrityError as exc:
        err_msg = str(exc).lower()
        if "unique" in err_msg or "conflict" in err_msg:
            if "pallet_number" in err_msg:
                raise PalletConflictError(f"Pallet number '{pallet_number}' already exists.") from exc
            if "barcode" in err_msg:
                raise PalletConflictError(f"Active pallet with barcode '{barcode}' already exists.") from exc
            if "location" in err_msg:
                raise LocationOccupiedError(f"Storage location '{destination_code}' is already occupied.") from exc
            raise PalletConflictError("Inventory uniqueness conflict encountered.") from exc
        raise WarehouseError("Database integrity violation during load operation.") from exc
    except ValidationError as exc:
        raise WarehouseError(str(exc.message_dict if hasattr(exc, "message_dict") else exc)) from exc


def unload_pallet(location_code: str, expected_pallet_id: int, operator=None):
    """
    Unloads an active pallet from a storage location.

    Executes within an atomic transaction:
      1. Validates location (must exist and not be A1).
      2. Validates location is occupied by the expected active pallet ID.
      3. Sets pallet location to None and unloaded_at to the current timestamp.
      4. Saves and validates Pallet.
      5. Creates the UNLOAD StockMovement referencing the original location.

    Raises domain exceptions mapped to appropriate HTTP status codes:
      - LocationNotFoundError (404)
      - InvalidLocationError (400)
      - LocationEmptyError (409)
      - StalePalletError (409)
      - WarehouseError / ValidationError (400)
    """
    location_code = location_code.strip().upper() if location_code else ""

    if not location_code:
        raise WarehouseError("Location code must be provided.")

    if location_code == "A1":
        raise InvalidLocationError("A1 is a transfer point and does not hold persistent pallets.")

    if not expected_pallet_id:
        raise WarehouseError("Expected pallet ID must be provided.")

    op_time = timezone.now()

    try:
        with transaction.atomic():
            try:
                location = (
                    StorageLocation.objects.select_for_update()
                    .filter(code=location_code)
                    .first()
                )
                if not location:
                    raise LocationNotFoundError(f"Storage location '{location_code}' does not exist.")
            except DatabaseError as exc:
                if "select_for_update" in str(exc).lower():
                    location = StorageLocation.objects.filter(code=location_code).first()
                    if not location:
                        raise LocationNotFoundError(f"Storage location '{location_code}' does not exist.")
                else:
                    raise

            if location.is_transfer_point:
                raise InvalidLocationError("A1 transfer point cannot hold pallets to unload.")

            # Find active pallet at this location
            try:
                active_pallet = (
                    Pallet.objects.select_for_update()
                    .filter(location=location, unloaded_at__isnull=True)
                    .first()
                )
            except DatabaseError:
                active_pallet = Pallet.objects.filter(
                    location=location, unloaded_at__isnull=True
                ).first()

            if not active_pallet:
                raise LocationEmptyError(f"Storage location '{location_code}' has no active pallet to unload.")

            # Validate expected pallet ID
            if active_pallet.id != expected_pallet_id:
                raise StalePalletError(
                    f"Pallet ID mismatch at '{location_code}': expected {expected_pallet_id}, found {active_pallet.id}."
                )

            # Update pallet state to unloaded
            active_pallet.location = None
            active_pallet.unloaded_at = op_time
            active_pallet.full_clean()
            active_pallet.save()

            # Record single UNLOAD StockMovement
            StockMovement.objects.create(
                pallet=active_pallet,
                location=location,
                performed_by=operator,
                operation_type=StockMovement.OperationType.UNLOAD,
                timestamp=op_time,
            )

            # Refresh location state
            location.refresh_from_db()
            return active_pallet, location

    except OperationalError as exc:
        err_msg = str(exc).lower()
        if "locked" in err_msg or "busy" in err_msg:
            raise TransientLockError("Database is temporarily locked. Please retry.") from exc
        raise WarehouseError("Database operational error during unload operation.") from exc
    except IntegrityError as exc:
        raise WarehouseError("Database integrity violation during unload operation.") from exc
    except ValidationError as exc:
        raise WarehouseError(str(exc.message_dict if hasattr(exc, "message_dict") else exc)) from exc
