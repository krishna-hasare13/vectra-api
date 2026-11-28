"""
Custom domain exceptions for warehouse operations in VECTRA.
These are caught by the view layer and mapped to appropriate HTTP status codes.
"""


class WarehouseError(Exception):
    """Base exception for all warehouse domain errors."""
    default_message = "Warehouse operation failed."

    def __init__(self, message=None):
        super().__init__(message or self.default_message)
        self.message = message or self.default_message


class LocationNotFoundError(WarehouseError):
    """Raised when a referenced location does not exist in the warehouse grid."""
    pass


class InvalidLocationError(WarehouseError):
    """Raised when an operation targets an invalid location (e.g. A1 transfer point)."""
    pass


class LocationOccupiedError(WarehouseError):
    """Raised when attempting to load into an already occupied storage location."""
    pass


class LocationEmptyError(WarehouseError):
    """Raised when attempting to unload from an unoccupied location."""
    pass


class PalletConflictError(WarehouseError):
    """Raised when a pallet number or active barcode already exists."""
    pass


class StalePalletError(WarehouseError):
    """Raised when the expected pallet ID does not match the active pallet at the location."""
    pass


class TransientLockError(WarehouseError):
    """Raised when a transient database lock contention occurs (e.g. SQLite database locked)."""
    default_message = "Warehouse database is temporarily busy. Please retry shortly."

