import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

class Desk(models.Model):
    OPEN = 'buka'
    BREAK = 'istirahat'
    CLOSED = 'tutup'
    STATUS_CHOICES = [(OPEN, 'Buka'), (BREAK, 'Istirahat'), (CLOSED, 'Tutup')]
    number = models.PositiveSmallIntegerField(primary_key=True)
    name = models.CharField(max_length=30)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=OPEN)
    active_operator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='active_desks')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['number']

    def __str__(self):
        return self.name

class ServiceControl(models.Model):
    AUTO = 'auto'
    FORCE_OPEN = 'open'
    FORCE_CLOSED = 'closed'
    MODE_CHOICES = [(AUTO, 'Otomatis sesuai jadwal'), (FORCE_OPEN, 'Buka manual'), (FORCE_CLOSED, 'Tutup manual')]
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default=AUTO)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Kontrol pendaftaran: {self.get_mode_display()}'

    @classmethod
    def current(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

class DailyCounter(models.Model):
    date = models.DateField(unique=True)
    last_number = models.PositiveIntegerField(default=0)

class Ticket(models.Model):
    STUDENT = 'mahasiswa'
    GENERAL = 'umum'
    CATEGORY_CHOICES = [(STUDENT, 'Mahasiswa'), (GENERAL, 'Umum')]
    WAITING = 'menunggu'
    CALLED = 'dipanggil'
    DONE = 'selesai'
    MISSED = 'terlewat'
    CANCELLED = 'dibatalkan'
    STATUS_CHOICES = [(WAITING, 'Menunggu'), (CALLED, 'Dipanggil'), (DONE, 'Selesai'), (MISSED, 'Terlewat'), (CANCELLED, 'Dibatalkan')]

    id = models.BigAutoField(primary_key=True)
    public_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    service_date = models.DateField(default=timezone.localdate, db_index=True)
    daily_number = models.PositiveIntegerField()
    ticket_number = models.CharField(max_length=12)
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES, default=STUDENT)
    visitor_name = models.CharField(max_length=120)
    nim = models.CharField(max_length=13, blank=True, null=True, db_index=True)
    registered_at = models.DateTimeField(default=timezone.now)
    # For this simplified workflow, the call action is the operational start of service.
    service_started_at = models.DateTimeField(blank=True, null=True)
    last_called_at = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=WAITING, db_index=True)
    call_count = models.PositiveSmallIntegerField(default=0)
    queue_position = models.PositiveIntegerField(blank=True, null=True, db_index=True)
    skip_count = models.PositiveSmallIntegerField(default=0)
    assigned_desk = models.ForeignKey(Desk, blank=True, null=True, on_delete=models.SET_NULL, related_name='tickets')
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.SET_NULL, related_name='handled_tickets')
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['registered_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['service_date', 'daily_number'], name='unique_daily_ticket_sequence'),
            models.UniqueConstraint(fields=['service_date', 'nim'], condition=Q(nim__isnull=False, status__in=['menunggu', 'dipanggil']), name='unique_active_student_ticket_per_day'),
        ]

    def __str__(self):
        return f'{self.ticket_number} - {self.visitor_name}'

    @property
    def wait_seconds(self):
        if self.service_started_at:
            return max(0, int((self.service_started_at - self.registered_at).total_seconds()))
        return None

    @property
    def service_seconds(self):
        if self.completed_at and self.service_started_at:
            return max(0, int((self.completed_at - self.service_started_at).total_seconds()))
        return None

class Announcement(models.Model):
    title = models.CharField(max_length=150)
    body = models.TextField(blank=True)
    pdf_file = models.FileField(upload_to='announcements/%Y/%m/', blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
