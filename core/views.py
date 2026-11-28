"""
Health check view for VECTRA.

GET /health/
  - Allowed for all users (no authentication required).
  - Returns HTTP 200 with {"status": "ok"} when the database is reachable.
  - Returns HTTP 503 with {"status": "unavailable", "detail": "..."} otherwise.
"""

from django.db import connection, OperationalError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthCheckView(APIView):
    """Lightweight liveness + readiness probe."""

    authentication_classes = []  # no auth attempted
    permission_classes = [AllowAny]

    def get(self, request):
        try:
            # Execute the cheapest possible query to verify DB connectivity.
            connection.ensure_connection()
        except OperationalError as exc:
            return Response(
                {"status": "unavailable", "detail": str(exc)},
                status=503,
            )
        return Response({"status": "ok"}, status=200)
