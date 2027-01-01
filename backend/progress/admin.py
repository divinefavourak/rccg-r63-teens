"""
Admin for the Progress domain.

`SpiritualAction` is an append-only audit stream and `StreakState` is a
machine-maintained cache: both are registered read-only so a well-meaning edit
in the admin can't desynchronise the streak from the events that produced it.
"""
from django.contrib import admin

from .models import (
    GraceDayLedger, SpiritualAction, StreakPause, StreakRestore, StreakRestoreDay,
    StreakState,
)


class ReadOnlyAdmin(admin.ModelAdmin):
    """View-only: no add, change or delete from the admin."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SpiritualAction)
class SpiritualActionAdmin(ReadOnlyAdmin):
    list_display = ('user', 'action_type', 'occurred_on', 'occurred_at', 'source_reference')
    list_filter = ('action_type', 'occurred_on')
    search_fields = ('user__username', 'user__email', 'source_reference')
    date_hierarchy = 'occurred_on'
    ordering = ('-occurred_at',)


@admin.register(StreakState)
class StreakStateAdmin(ReadOnlyAdmin):
    list_display = ('user', 'current_length', 'longest_length', 'last_active_on', 'started_on')
    search_fields = ('user__username', 'user__email')
    ordering = ('-current_length',)


@admin.register(GraceDayLedger)
class GraceDayLedgerAdmin(ReadOnlyAdmin):
    list_display = ('user', 'delta', 'reason', 'covered_on', 'effective_month', 'created_at')
    list_filter = ('reason',)
    search_fields = ('user__username', 'user__email')
    date_hierarchy = 'created_at'
    ordering = ('-created_at',)


@admin.register(StreakPause)
class StreakPauseAdmin(ReadOnlyAdmin):
    list_display = ('user', 'start_on', 'end_on', 'created_at')
    search_fields = ('user__username', 'user__email')
    date_hierarchy = 'start_on'
    ordering = ('-start_on',)


@admin.register(StreakRestoreDay)
class StreakRestoreDayAdmin(admin.ModelAdmin):
    """
    The one thing here staff do edit. A day on which no devotional went out is
    added by itself after midnight; add one by hand for any other reason. It stops counting as missed, and anyone whose streak has already been
    reset by it is offered it back in the app.
    """

    list_display = ('day', 'note', 'created_at')
    ordering = ('-day',)


@admin.register(StreakRestore)
class StreakRestoreAdmin(ReadOnlyAdmin):
    list_display = ('user', 'day', 'created_at')
    list_filter = ('day',)
    search_fields = ('user__username', 'user__email')
    ordering = ('-created_at',)
