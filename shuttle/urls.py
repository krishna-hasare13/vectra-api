"""
URL routing for warehouse shuttle monitoring endpoints in VECTRA.
"""

from django.urls import path
from shuttle.views import ShuttleDetailView

urlpatterns = [
    path("api/v1/shuttle/", ShuttleDetailView.as_view(), name="shuttle-detail"),
]
