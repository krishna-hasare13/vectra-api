"""
API views for warehouse analytics in VECTRA.
"""

from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAuditorOrAdmin
from analytics.serializers import AnalyticsHistorySerializer, AnalyticsSummarySerializer
from analytics.services import get_analytics_history, get_analytics_summary


class AnalyticsSummaryView(APIView):
    """
    Return current warehouse capacity, occupied slots, free slots, and occupancy percentage.
    Restricted to Admin and Auditor roles.
    """

    permission_classes = [IsAuditorOrAdmin]

    @extend_schema(
        summary="Warehouse analytics summary",
        description="Returns current storage capacity, occupied count, free count, and occupancy percentage excluding transfer point A1.",
        responses={
            200: AnalyticsSummarySerializer,
            401: OpenApiResponse(description="Authentication required"),
            403: OpenApiResponse(description="Permission denied (Admin or Auditor required)"),
        },
    )
    def get(self, request, *args, **kwargs):
        data = get_analytics_summary()
        serializer = AnalyticsSummarySerializer(data)
        return Response(serializer.data, status=status.HTTP_200_OK)


class AnalyticsHistoryView(APIView):
    """
    Return 7 consecutive calendar dates of occupancy history ending today in Asia/Kolkata.
    Restricted to Admin and Auditor roles.
    """

    permission_classes = [IsAuditorOrAdmin]

    @extend_schema(
        summary="Warehouse 7-day occupancy history",
        description="Returns 7 consecutive calendar days of warehouse occupancy in ascending order ending today. Timezone: Asia/Kolkata.",
        responses={
            200: AnalyticsHistorySerializer,
            401: OpenApiResponse(description="Authentication required"),
            403: OpenApiResponse(description="Permission denied (Admin or Auditor required)"),
        },
    )
    def get(self, request, *args, **kwargs):
        data = get_analytics_history()
        serializer = AnalyticsHistorySerializer(data)
        return Response(serializer.data, status=status.HTTP_200_OK)
