from django.contrib.auth.models import AbstractUser
from django.db import models

class User(AbstractUser):
    ROOT = 'root'
    ADMIN = 'admin'
    STAFF = 'petugas'
    ROLE_CHOICES = [(ROOT, 'Root / Super Admin'), (ADMIN, 'Admin'), (STAFF, 'Petugas')]
    role = models.CharField(max_length=12, choices=ROLE_CHOICES, default=STAFF)
    full_name = models.CharField(max_length=120, blank=True)
    assigned_desk = models.PositiveSmallIntegerField(null=True, blank=True)
    profile_photo = models.ImageField(upload_to='profiles/', blank=True, null=True)
    show_name_on_display = models.BooleanField(default=True, help_text='Tampilkan nama petugas pada halaman mahasiswa dan Display TV.')

    @property
    def display_name(self):
        return self.full_name or self.get_full_name() or self.username

    @property
    def is_management(self):
        return self.role in (self.ROOT, self.ADMIN)

    def save(self, *args, **kwargs):
        if self.role in (self.ROOT, self.ADMIN):
            self.is_staff = True
        else:
            self.is_staff = False
        # Root privileges are enforced by the application role checks, not Django's
        # unrestricted superuser flag, so the protected Root account cannot bypass them.
        self.is_superuser = False
        super().save(*args, **kwargs)
