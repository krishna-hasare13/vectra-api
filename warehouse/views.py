"""
API views for warehouse grid locations, pallet inventory, load, and unload operations in VECTRA.
"""

from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import status
from rest_framework.generics import GenericAPIView, ListAPIView, RetrieveAPIView
from rest_framework.response import Response

from accounts.permissions import HasApplicationRole, IsTechnicianOrAdmin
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
from warehouse.models import Pallet, StorageLocation
from warehouse.serializers import (
    LoadPalletRequestSerializer,
    OperationResponseSerializer,
    PalletDetailSerializer,
    StorageLocationSerializer,
    UnloadPalletRequestSerializer,
)
from warehouse.services import load_pallet, unload_pallet


# ---------------------------------------------------------------------------
# Warehouse Grid Views
# ---------------------------------------------------------------------------

class StorageLocationListView(ListAPIView):
    """List all 25 warehouse grid locations in deterministic row-major order."""

    permission_classes = [HasApplicationRole]
    serializer_class = StorageLocationSerializer
    queryset = (
        StorageLocation.objects.select_related("pallet")
        .all()
        .order_major_order()
        if hasattr(StorageLocation.objects, "order_major_order")
        else StorageLocation.objects.select_related("pallet").all().order_by("row", "column")
    )

    @extend_schema(
        summary="List all warehouse locations",
        description="Returns all 25 warehouse grid locations in row-major order with status and nested pallet.",
        responses={200: StorageLocationSerializer(many=True)},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class StorageLocationDetailView(RetrieveAPIView):
    """Retrieve details for a specific warehouse grid location by code (e.g. A1, B2)."""

    permission_classes = [HasApplicationRole]
    serializer_class = StorageLocationSerializer
    lookup_field = "code"

    def get_queryset(self):
        return StorageLocation.objects.select_related("pallet").all()

    def get_object(self):
        code = self.kwargs.get(self.lookup_field, "").strip().upper()
        self.kwargs[self.lookup_field] = code
        return super().get_object()

    @extend_schema(
        summary="Get location details",
        description="Retrieve details for a specific warehouse location by its 2-character code.",
        responses={
            200: StorageLocationSerializer,
            404: OpenApiResponse(description="Location not found"),
        },
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


# ---------------------------------------------------------------------------
# Pallet Inventory Views
# ---------------------------------------------------------------------------

class PalletListView(ListAPIView):
    """List current active pallets by default."""

    permission_classes = [HasApplicationRole]
    serializer_class = PalletDetailSerializer

    def get_queryset(self):
        # Deterministic ordering by loaded_at descending, then ID
        return (
            Pallet.objects.select_related("location")
            .filter(unloaded_at__isnull=True)
            .order_by("-loaded_at", "id")
        )

    @extend_schema(
        summary="List active pallets",
        description="Returns currently active pallets in the warehouse with location codes.",
        responses={200: PalletDetailSerializer(many=True)},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class PalletDetailView(RetrieveAPIView):
    """Retrieve details for a pallet by ID (supports active and historical unloaded pallets)."""

    permission_classes = [HasApplicationRole]
    serializer_class = PalletDetailSerializer
    queryset = Pallet.objects.select_related("location").all()

    @extend_schema(
        summary="Get pallet details",
        description="Retrieve full details for an active or historical pallet by ID.",
        responses={
            200: PalletDetailSerializer,
            404: OpenApiResponse(description="Pallet not found"),
        },
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


# ---------------------------------------------------------------------------
# Load and Unload Mutation Views
# ---------------------------------------------------------------------------

class LoadPalletView(GenericAPIView):
    """Load a new pallet into an unoccupied storage location (Technician or Admin)."""

    permission_classes = [IsTechnicianOrAdmin]
    serializer_class = LoadPalletRequestSerializer

    @extend_schema(
        summary="Load a pallet",
        description="Store a new active pallet into a destination storage location. Records a LOAD movement.",
        request=LoadPalletRequestSerializer,
        responses={
            201: OperationResponseSerializer,
            400: OpenApiResponse(description="Validation error or prohibited destination (A1)"),
            404: OpenApiResponse(description="Destination location does not exist"),
            409: OpenApiResponse(description="Location already occupied, duplicate pallet number, or duplicate active barcode"),
            503: OpenApiResponse(description="Database lock contention; retry after delay"),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            pallet, location = load_pallet(
                pallet_number=data["pallet_number"],
                barcode=data["barcode"],
                product_name=data["product_name"],
                quantity=data["quantity"],
                destination_code=data["destination"],
                operator=request.user,
            )
        except LocationNotFoundError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except InvalidLocationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except (LocationOccupiedError, PalletConflictError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except TransientLockError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
                headers={"Retry-After": "1"},
            )
        except WarehouseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        response_data = {
            "pallet": PalletDetailSerializer(pallet).data,
            "location": StorageLocationSerializer(location).data,
        }
        return Response(response_data, status=status.HTTP_201_CREATED)


class UnloadPalletView(GenericAPIView):
    """Unload an active pallet from a storage location (Technician or Admin)."""

    permission_classes = [IsTechnicianOrAdmin]
    serializer_class = UnloadPalletRequestSerializer

    @extend_schema(
        summary="Unload a pallet",
        description="Unload an active pallet from a storage location. Records an UNLOAD movement and frees the slot.",
        request=UnloadPalletRequestSerializer,
        responses={
            200: OperationResponseSerializer,
            400: OpenApiResponse(description="Validation error or prohibited source (A1)"),
            404: OpenApiResponse(description="Location does not exist"),
            409: OpenApiResponse(description="Location is empty or expected pallet ID does not match"),
            503: OpenApiResponse(description="Database lock contention; retry after delay"),
        },
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            pallet, location = unload_pallet(
                location_code=data["location"],
                expected_pallet_id=data["pallet_id"],
                operator=request.user,
            )
        except LocationNotFoundError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except InvalidLocationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except (LocationEmptyError, StalePalletError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        except TransientLockError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
                headers={"Retry-After": "1"},
            )
        except WarehouseError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        response_data = {
            "pallet": PalletDetailSerializer(pallet).data,
            "location": StorageLocationSerializer(location).data,
        }
        return Response(response_data, status=status.HTTP_200_OK)
