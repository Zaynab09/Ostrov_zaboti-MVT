from django.contrib import admin

from .models import ShelterStaff


@admin.register(ShelterStaff)
class ShelterStaffAdmin(admin.ModelAdmin):
    list_display = ("shelter", "user", "position")
    search_fields = ("shelter__name", "user__username")
    autocomplete_fields = ("user",)
    raw_id_fields = ("shelter",)
