"""
Serializers for warehouse shuttle monitoring in VECTRA.
"""

from rest_framework import serializers
from shuttle.models import Shuttle


class ShuttleSerializer(serializers.ModelSerializer):
    """Serializer for the warehouse shuttle status and battery level."""

    battery_level = serializers.IntegerField(
        source="battery_percentage",
        help_text="Current battery level percentage (0-100).",
    )

    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_level"]
