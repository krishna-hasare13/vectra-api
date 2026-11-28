"""
API views for warehouse shuttle monitoring in VECTRA.
"""

from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import HasApplicationRole
from shuttle.models import Shuttle
from shuttle.serializers import ShuttleSerializer


class ShuttleDetailView(APIView):
    """
    Retrieve the single configured warehouse shuttle (SH-001).
    Accessible to Admin, Auditor, and Technician roles.
    """

    permission_classes = [HasApplicationRole]

    @extend_schema(
        summary="Warehouse shuttle status",
        description="Returns current status, identifier, and battery level of the warehouse shuttle (SH-001).",
        responses={
            200: ShuttleSerializer,
            401: OpenApiResponse(description="Authentication required"),
            403: OpenApiResponse(description="Permission denied (Application role required)"),
            404: OpenApiResponse(description="Configured shuttle not found"),
        },
    )
    def get(self, request, *args, **kwargs):
        shuttle = Shuttle.objects.filter(identifier="SH-001").first()
        if not shuttle:
            # Deterministic single-shuttle fallback policy if exactly one exists
            if Shuttle.objects.count() == 1:
                shuttle = Shuttle.objects.first()
            else:
                return Response(
                    {"detail": "Configured shuttle SH-001 not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )

        serializer = ShuttleSerializer(shuttle)
        return Response(serializer.data, status=status.HTTP_200_OK)
