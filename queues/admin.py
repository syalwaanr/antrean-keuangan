from django.contrib import admin
from .models import Desk, ServiceControl, Ticket, Announcement, DailyCounter
admin.site.register(Desk)
admin.site.register(ServiceControl)
@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ('ticket_number', 'visitor_name', 'nim', 'service_date', 'status', 'assigned_desk', 'registered_at', 'service_started_at', 'completed_at')
    list_filter = ('service_date', 'status', 'assigned_desk', 'category')
    search_fields = ('ticket_number', 'visitor_name', 'nim')
admin.site.register(Announcement)
admin.site.register(DailyCounter)
