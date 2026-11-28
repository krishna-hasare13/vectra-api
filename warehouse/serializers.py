"""
Serializers for warehouse REST APIs in VECTRA.
"""

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from warehouse.models import Pallet, StorageLocation


class PalletSummarySerializer(serializers.ModelSerializer):
    """Compact summary of a pallet for nesting inside StorageLocation."""

    class Meta:
        model = Pallet
        fields = (
            "id",
            "pallet_number",
            "barcode",
            "product_name",
            "quantity",
            "loaded_at",
            "unloaded_at",
        )
        read_only_fields = fields


class PalletDetailSerializer(serializers.ModelSerializer):
    """Full detail of a pallet including location code."""

    location = serializers.CharField(source="location.code", allow_null=True, read_only=True)

    class Meta:
        model = Pallet
        fields = (
            "id",
            "pallet_number",
            "barcode",
            "product_name",
            "quantity",
            "location",
            "loaded_at",
            "unloaded_at",
        )
        read_only_fields = fields


class StorageLocationSerializer(serializers.ModelSerializer):
    """Grid storage location representation with status and nested pallet."""

    status = serializers.SerializerMethodField()
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = StorageLocation
        fields = (
            "id",
            "code",
            "row",
            "column",
            "is_transfer_point",
            "status",
            "pallet",
        )
        read_only_fields = fields

    def get_status(self, obj: StorageLocation) -> str:
        if obj.is_transfer_point:
            return "TRANSFER"
        if hasattr(obj, "pallet") and obj.pallet and obj.pallet.unloaded_at is None:
            return "OCCUPIED"
        return "FREE"

    @extend_schema_field(PalletSummarySerializer(allow_null=True))
    def get_pallet(self, obj: StorageLocation):
        if hasattr(obj, "pallet") and obj.pallet and obj.pallet.unloaded_at is None:
            return PalletSummarySerializer(obj.pallet).data
        return None


class LoadPalletRequestSerializer(serializers.Serializer):
    """Request payload for loading a pallet into a destination location."""

    pallet_number = serializers.CharField(max_length=50, allow_blank=False)
    barcode = serializers.CharField(max_length=100, allow_blank=False)
    product_name = serializers.CharField(max_length=200, allow_blank=False)
    quantity = serializers.IntegerField(min_value=1)
    destination = serializers.CharField(max_length=10, allow_blank=False)

    def validate_pallet_number(self, value):
        val = value.strip()
        if not val:
            raise serializers.ValidationError("Pallet number must not be blank.")
        return val

    def validate_barcode(self, value):
        val = value.strip()
        if not val:
            raise serializers.ValidationError("Barcode must not be blank.")
        return val

    def validate_product_name(self, value):
        val = value.strip()
        if not val:
            raise serializers.ValidationError("Product name must not be blank.")
        return val

    def validate_destination(self, value):
        val = value.strip().upper()
        if not val:
            raise serializers.ValidationError("Destination must not be blank.")
        if val == "A1":
            raise serializers.ValidationError("A1 is a transfer point and cannot hold a persistent pallet.")
        return val

    def validate(self, attrs):
        # Disallow unexpected fields
        unexpected = set(self.initial_data.keys()) - set(self.fields.keys())
        if unexpected:
            raise serializers.ValidationError(f"Unexpected field(s): {', '.join(unexpected)}")
        return attrs


class UnloadPalletRequestSerializer(serializers.Serializer):
    """Request payload for unloading a pallet from a source location."""

    location = serializers.CharField(max_length=10, allow_blank=False)
    pallet_id = serializers.IntegerField(min_value=1)

    def validate_location(self, value):
        val = value.strip().upper()
        if not val:
            raise serializers.ValidationError("Location must not be blank.")
        if val == "A1":
            raise serializers.ValidationError("A1 transfer point cannot hold persistent pallets to unload.")
        return val

    def validate(self, attrs):
        unexpected = set(self.initial_data.keys()) - set(self.fields.keys())
        if unexpected:
            raise serializers.ValidationError(f"Unexpected field(s): {', '.join(unexpected)}")
        return attrs


class OperationResponseSerializer(serializers.Serializer):
    """Standard response representation for pallet load and unload operations."""

    pallet = PalletDetailSerializer()
    location = StorageLocationSerializer()
