"""
Warehouse admin registrations for VECTRA.

Admin is for development inspection and read-only auditing only.
Direct inventory modifications through admin are disabled to prevent
bypassing the warehouse service layer, which enforces business rules,
A1 restrictions and movement history creation within atomic transactions.
"""

from django.contrib import admin

from .models import Pallet, StockMovement, StorageLocation


# ---------------------------------------------------------------------------
# StorageLocation
# ---------------------------------------------------------------------------

@admin.register(StorageLocation)
class StorageLocationAdmin(admin.ModelAdmin):
    list_display = ("code", "row", "column", "is_transfer_point", "is_occupied")
    list_filter = ("is_transfer_point", "row", "column")
    search_fields = ("code",)
    ordering = ("row", "column")
    readonly_fields = ("code", "row", "column", "is_transfer_point")

    def is_occupied(self, obj):
        return obj.is_occupied
    is_occupied.boolean = True
    is_occupied.short_description = "Occupied"

    def has_add_permission(self, request):
        """Locations are created by the seed command, not through admin."""
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    actions = None


# ---------------------------------------------------------------------------
# Pallet
# ---------------------------------------------------------------------------

@admin.register(Pallet)
class PalletAdmin(admin.ModelAdmin):
    list_display = (
        "pallet_number", "product_name", "quantity",
        "location", "loaded_at", "unloaded_at",
    )
    list_filter = ("loaded_at", "unloaded_at")
    search_fields = ("pallet_number", "barcode", "product_name")
    ordering = ("-loaded_at",)
    readonly_fields = (
        "pallet_number", "barcode", "product_name", "quantity",
        "location", "loaded_at", "unloaded_at",
    )

    def has_add_permission(self, request):
        """Pallets must be created through the warehouse service layer."""
        return False

    def has_change_permission(self, request, obj=None):
        """Pallet state must only change through the service layer."""
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    actions = None


# ---------------------------------------------------------------------------
# StockMovement
# ---------------------------------------------------------------------------

@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "timestamp", "operation_type", "pallet", "location", "performed_by",
    )
    list_filter = ("operation_type", "timestamp")
    search_fields = ("pallet__pallet_number", "location__code", "performed_by__username")
    ordering = ("-timestamp",)
    readonly_fields = (
        "pallet", "location", "performed_by", "operation_type", "timestamp",
    )

    def has_add_permission(self, request):
        """Movement records are created exclusively by the service layer."""
        return False

    def has_change_permission(self, request, obj=None):
        """Movement records are append-only."""
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    actions = None
