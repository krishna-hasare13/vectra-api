"""
Serializers for warehouse analytics API endpoints in VECTRA.
"""

from rest_framework import serializers


class AnalyticsSummarySerializer(serializers.Serializer):
    """Warehouse inventory summary including total capacity, occupied, free, and percentage."""

    total_capacity = serializers.IntegerField(
        help_text="Total warehouse storage capacity excluding transfer point A1."
    )
    occupied_count = serializers.IntegerField(
        help_text="Number of storage slots currently occupied by active pallets."
    )
    free_count = serializers.IntegerField(
        help_text="Number of storage slots currently available."
    )
    occupancy_percentage = serializers.FloatField(
        help_text="Current warehouse occupancy percentage (0.00 to 100.00)."
    )


class DailyOccupancySerializer(serializers.Serializer):
    """Occupancy statistics for a single calendar day."""

    date = serializers.CharField(help_text="Calendar date in YYYY-MM-DD format.")
    occupied_count = serializers.IntegerField(
        help_text="Number of pallets occupying storage at the end of this calendar day (or current count for today)."
    )
    free_count = serializers.IntegerField(
        help_text="Number of free storage slots at the end of this calendar day."
    )
    occupancy_percentage = serializers.FloatField(
        help_text="Occupancy percentage at the end of this calendar day."
    )


class AnalyticsHistorySerializer(serializers.Serializer):
    """Seven-day occupancy history response in ascending chronological order."""

    days = serializers.IntegerField(help_text="Number of consecutive calendar days returned.")
    timezone = serializers.CharField(help_text="Timezone used for daily boundaries (Asia/Kolkata).")
    history = DailyOccupancySerializer(many=True, help_text="Chronological 7-day occupancy array ending today.")
