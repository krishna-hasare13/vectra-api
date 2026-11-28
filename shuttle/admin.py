"""
Shuttle admin registration for VECTRA.
"""

from django.contrib import admin

from .models import Shuttle


@admin.register(Shuttle)
class ShuttleAdmin(admin.ModelAdmin):
    list_display = ("identifier", "status", "battery_percentage")
    list_filter = ("status",)
    search_fields = ("identifier",)
    readonly_fields = ("identifier",)
