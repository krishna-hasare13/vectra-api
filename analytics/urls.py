"""
URL routing for warehouse analytics endpoints in VECTRA.
"""

from django.urls import path
from analytics.views import AnalyticsHistoryView, AnalyticsSummaryView

urlpatterns = [
    path("api/v1/analytics/summary/", AnalyticsSummaryView.as_view(), name="analytics-summary"),
    path("api/v1/analytics/history/", AnalyticsHistoryView.as_view(), name="analytics-history"),
]
