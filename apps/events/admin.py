from django.contrib import admin

from apps.notifications.messages import CHANGED, NEW, event_message, rehearsal_message
from apps.notifications.utils import push_line_message

from .models import (EventPartFolder, ExtraPractice, ExtraPracticeResponse, LeaveRequest, PartAssignment,
                     PerformanceAttendance, PerformanceEvent,
                     Rehearsal, RehearsalAttendance, RehearsalQRToken, Setlist)


class RehearsalInline(admin.TabularInline):
    model = Rehearsal
    extra = 1
    fields = ['sequence', 'date', 'venue', 'time_slot']


class SetlistInline(admin.TabularInline):
    model = Setlist
    extra = 1
    fields = ['order', 'score', 'unarchived_title', 'unarchived_reason']


class EventPartFolderInline(admin.TabularInline):
    model = EventPartFolder
    extra = 0
    fields = ['family', 'drive_url']


@admin.register(PerformanceEvent)
class PerformanceEventAdmin(admin.ModelAdmin):
    list_display = ['name', 'type', 'performance_date', 'status']
    list_filter = ['type', 'status']
    search_fields = ['name']
    inlines = [RehearsalInline, SetlistInline, EventPartFolderInline]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            push_line_message(event_message(obj, NEW, request))

    def save_formset(self, request, form, formset, change):
        if formset.model is not Rehearsal:
            super().save_formset(request, form, formset, change)
            return

        existing_pks = {f.instance.pk for f in formset.forms if f.instance.pk}
        super().save_formset(request, form, formset, change)

        for f in formset.forms:
            obj = f.instance
            if obj.pk and obj.pk not in existing_pks and not f.cleaned_data.get('DELETE', False):
                push_line_message(rehearsal_message(obj, NEW, request))


@admin.register(Rehearsal)
class RehearsalAdmin(admin.ModelAdmin):
    list_display = ['event', 'sequence', 'date', 'venue', 'time_slot']
    list_filter = ['event']
    search_fields = ['event__name']

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            push_line_message(rehearsal_message(obj, NEW, request))
        elif 'date' in form.changed_data or 'venue' in form.changed_data:
            push_line_message(rehearsal_message(obj, CHANGED, request))


@admin.register(RehearsalQRToken)
class RehearsalQRTokenAdmin(admin.ModelAdmin):
    list_display = ['rehearsal', 'token', 'expires_at', 'is_active']
    list_filter = ['is_active']


@admin.register(RehearsalAttendance)
class RehearsalAttendanceAdmin(admin.ModelAdmin):
    list_display = ['rehearsal', 'member', 'status', 'checked_in_at']
    list_filter = ['status', 'rehearsal__event']
    search_fields = ['member__name']


@admin.register(PerformanceAttendance)
class PerformanceAttendanceAdmin(admin.ModelAdmin):
    list_display = ['event', 'member', 'intent', 'attended', 'checked_in_at']
    list_filter = ['event', 'intent', 'attended']
    search_fields = ['member__name']


@admin.register(Setlist)
class SetlistAdmin(admin.ModelAdmin):
    list_display = ['event', 'order', 'score', 'unarchived_title']
    list_filter = ['event']


@admin.register(PartAssignment)
class PartAssignmentAdmin(admin.ModelAdmin):
    list_display = ['setlist', 'member', 'instrument', 'section']
    list_filter = ['setlist__event', 'instrument']


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ['member', 'rehearsal', 'status', 'reviewed_by', 'reviewed_at']
    list_filter = ['status', 'rehearsal__event']
    search_fields = ['member__name']


class ExtraPracticeResponseInline(admin.TabularInline):
    model = ExtraPracticeResponse
    extra = 0
    fields = ['member', 'joining', 'note', 'updated_at']
    readonly_fields = ['updated_at']


@admin.register(ExtraPractice)
class ExtraPracticeAdmin(admin.ModelAdmin):
    list_display = ['rehearsal', 'start_time', 'end_time', 'room_fee', 'deadline']
    list_select_related = ['rehearsal__event']
    inlines = [ExtraPracticeResponseInline]
