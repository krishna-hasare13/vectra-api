"""
Root URL configuration for VECTRA.
"""

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView

from core.views import HealthCheckView

urlpatterns = [
    # Django admin
    path("admin/", admin.site.urls),

    # Health check – unauthenticated, used by evaluator as ready_path
    path("health/", HealthCheckView.as_view(), name="health-check"),

    # Accounts & Authentication
    path("", include("accounts.urls")),

    # Warehouse Inventory & Operations
    path("", include("warehouse.urls")),

    # Warehouse Analytics
    path("", include("analytics.urls")),

    # Shuttle Monitoring
    path("", include("shuttle.urls")),

    # OpenAPI schema (JSON)
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),

    # Swagger UI
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),

    # ReDoc alternative
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]
