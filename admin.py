from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .forms import AdminUserChangeForm, AdminUserCreationForm
from .models import User


@admin.register(User)
class VolunteerConnectUserAdmin(UserAdmin):
    form = AdminUserChangeForm
    add_form = AdminUserCreationForm
    fieldsets = UserAdmin.fieldsets + (
        ('VolunteerConnect access', {'fields': ('role',)}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'email', 'usable_password', 'password1', 'password2', 'role'),
        }),
    )
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_staff', 'is_active')
    list_filter = UserAdmin.list_filter + ('role',)
    search_fields = ('username', 'email', 'first_name', 'last_name')


admin.site.site_header = 'VolunteerConnect administration'
admin.site.site_title = 'VolunteerConnect admin'
admin.site.index_title = 'Manage your community'
