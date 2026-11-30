from django.contrib import admin
from .models import Audit, Competition, Evaluation, Event, Forecast, Revision


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Competition)
class CompetitionAdmin(admin.ModelAdmin):
    list_display = ("code", "enabled", "tournament", "rights_reference")
    readonly_fields = ("code", "enabled")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Event)
class EventAdmin(ReadOnly):
    list_display = ("external_id", "competition", "disputed")
    list_filter = ("disputed", "competition")
    search_fields = ("external_id",)


@admin.register(Revision)
class RevisionAdmin(ReadOnly):
    list_display = ("event_id", "source", "actor", "captured", "disputed")


@admin.register(Audit)
class AuditAdmin(ReadOnly):
    list_display = ("at", "actor", "action", "detail")


admin.site.register([Forecast, Evaluation], ReadOnly)
admin.site.site_header = "Administración deportiva"
