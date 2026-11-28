"""
URL routing for warehouse API endpoints in VECTRA.
"""

from django.urls import path

from warehouse.views import (
    LoadPalletView,
    PalletDetailView,
    PalletListView,
    StorageLocationDetailView,
    StorageLocationListView,
    UnloadPalletView,
)

urlpatterns = [
    # Grid locations
    path("api/v1/warehouse/locations/", StorageLocationListView.as_view(), name="warehouse-locations-list"),
    path("api/v1/warehouse/locations/<str:code>/", StorageLocationDetailView.as_view(), name="warehouse-locations-detail"),

    # Pallet inventory
    path("api/v1/warehouse/pallets/", PalletListView.as_view(), name="warehouse-pallets-list"),
    path("api/v1/warehouse/pallets/<int:pk>/", PalletDetailView.as_view(), name="warehouse-pallets-detail"),

    # Operations
    path("api/v1/warehouse/load/", LoadPalletView.as_view(), name="warehouse-load"),
    path("api/v1/warehouse/unload/", UnloadPalletView.as_view(), name="warehouse-unload"),
]
