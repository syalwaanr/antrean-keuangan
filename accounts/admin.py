from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (('Profil UMKT', {'fields': ('role', 'full_name', 'assigned_desk', 'profile_photo')}),)
    add_fieldsets = UserAdmin.add_fieldsets + (('Profil UMKT', {'fields': ('role', 'full_name', 'assigned_desk')}),)
    list_display = ('username', 'full_name', 'role', 'assigned_desk', 'is_active')
    list_filter = ('role', 'is_active', 'assigned_desk')
