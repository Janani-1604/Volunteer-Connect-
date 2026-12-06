from django import forms
from django.contrib.auth.forms import (
    AdminUserCreationForm as DjangoAdminUserCreationForm,
    AuthenticationForm,
    UserChangeForm,
    UserCreationForm,
)

from .models import User


class PortalAuthenticationForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({
            'autocomplete': 'username',
            'placeholder': 'Your username',
            'autofocus': True,
        })
        self.fields['password'].widget.attrs.update({
            'autocomplete': 'current-password',
            'placeholder': 'Your password',
        })
        

class VolunteerRegistrationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'first_name', 'last_name', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].required = True
        self.fields['username'].widget.attrs.update({
            'autocomplete': 'username',
            'placeholder': 'Choose a username',
        })
        self.fields['first_name'].widget.attrs.update({
            'autocomplete': 'given-name',
            'placeholder': 'First name',
        })
        self.fields['last_name'].widget.attrs.update({
            'autocomplete': 'family-name',
            'placeholder': 'Last name',
        })
        self.fields['email'].widget.attrs.update({
            'autocomplete': 'email',
            'placeholder': 'you@example.com',
        })
        self.fields['password1'].widget.attrs.update({
            'autocomplete': 'new-password',
            'placeholder': 'Create a password',
        })
        self.fields['password2'].widget.attrs.update({
            'autocomplete': 'new-password',
            'placeholder': 'Enter the password again',
        })

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.VOLUNTEER
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user


class AdminUserCreationForm(DjangoAdminUserCreationForm):
    role = forms.ChoiceField(
        choices=(
            (User.Role.VOLUNTEER, User.Role.VOLUNTEER.label),
            (User.Role.ORGANIZER, User.Role.ORGANIZER.label),
        ),
        initial=User.Role.VOLUNTEER,
    )

    class Meta(DjangoAdminUserCreationForm.Meta):
        model = User
        fields = ('username', 'email', 'role')


class AdminUserChangeForm(UserChangeForm):
    class Meta:
        model = User
        fields = '__all__'




