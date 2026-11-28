"""
Business logic and query services for warehouse analytics in VECTRA.
"""

import datetime
from zoneinfo import ZoneInfo
from django.conf import settings
from django.db import models
from django.utils import timezone

from warehouse.models import Pallet, StorageLocation


DEFAULT_WAREHOUSE_CAPACITY = 24
ANALYTICS_TIMEZONE = ZoneInfo("Asia/Kolkata")


def get_analytics_summary() -> dict:
    """
    Compute current warehouse capacity, occupied count, free count, and occupancy percentage.
    Storage capacity and occupancy strictly exclude transfer point A1.
    """
    total_capacity = StorageLocation.objects.filter(is_transfer_point=False).count()
    if total_capacity == 0:
        total_capacity = DEFAULT_WAREHOUSE_CAPACITY

    occupied_count = Pallet.objects.filter(
        location__isnull=False,
        location__is_transfer_point=False,
        unloaded_at__isnull=True,
    ).count()

    free_count = max(0, total_capacity - occupied_count)
    occupancy_percentage = round((occupied_count / total_capacity * 100), 2) if total_capacity > 0 else 0.0

    return {
        "total_capacity": total_capacity,
        "occupied_count": occupied_count,
        "free_count": free_count,
        "occupancy_percentage": occupancy_percentage,
    }


def get_analytics_history() -> dict:
    """
    Generate 7 consecutive calendar dates of warehouse occupancy in ascending chronological order ending today.
    Daily boundary is midnight (00:00:00) Asia/Kolkata.
    For completed days, occupancy represents the state at the end of that day (prior to next midnight).
    For today, occupancy represents the current inventory state and exactly matches summary.
    """
    now = timezone.now().astimezone(ANALYTICS_TIMEZONE)
    today = now.date()

    total_capacity = StorageLocation.objects.filter(is_transfer_point=False).count()
    if total_capacity == 0:
        total_capacity = DEFAULT_WAREHOUSE_CAPACITY

    history = []
    # 7 consecutive days: today - 6 days up to today (inclusive)
    dates = [today - datetime.timedelta(days=offset) for offset in reversed(range(7))]

    for day in dates:
        if day == today:
            # Current active inventory
            occ = Pallet.objects.filter(
                location__isnull=False,
                location__is_transfer_point=False,
                unloaded_at__isnull=True,
            ).count()
        else:
            # End of day cutoff: start of day + 1 in Asia/Kolkata
            next_midnight = datetime.datetime.combine(
                day + datetime.timedelta(days=1),
                datetime.time.min,
                tzinfo=ANALYTICS_TIMEZONE,
            )
            # Pallets loaded before next_midnight and not unloaded before next_midnight
            occ = (
                Pallet.objects.filter(loaded_at__lt=next_midnight)
                .filter(models.Q(unloaded_at__isnull=True) | models.Q(unloaded_at__gte=next_midnight))
                .count()
            )

        occ = min(occ, total_capacity)
        free = max(0, total_capacity - occ)
        pct = round((occ / total_capacity * 100), 2) if total_capacity > 0 else 0.0

        history.append({
            "date": day.isoformat(),
            "occupied_count": occ,
            "free_count": free,
            "occupancy_percentage": pct,
        })

    return {
        "days": len(history),
        "timezone": "Asia/Kolkata",
        "history": history,
    }
