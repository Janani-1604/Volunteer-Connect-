from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views


urlpatterns = [
    path('login/volunteer/', views.volunteer_login, name='volunteer-login'),
    path('register/volunteer/', views.volunteer_register, name='volunteer-register'),
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='accounts/password_reset_form.html',
            email_template_name='accounts/password_reset_email.html',
            subject_template_name='accounts/password_reset_subject.txt',
            success_url=reverse_lazy('password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='accounts/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='accounts/password_reset_confirm.html',
            success_url=reverse_lazy('password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'reset/done/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='accounts/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
    path('volunteer/', views.volunteer_dashboard, name='volunteer-dashboard'),
    path('volunteer/opportunities/', views.volunteer_opportunities, name='volunteer-opportunities'),
    path('volunteer/teams/', views.volunteer_teams, name='volunteer-teams'),
    path('volunteer/coupons/', views.volunteer_coupons, name='volunteer-coupons'),
    path('volunteer/coupons/<int:coupon_id>/claim/', views.claim_coupon, name='claim-coupon'),
    path('volunteer/profile/', views.edit_volunteer_profile, name='volunteer-profile'),
    path('volunteer/shifts/<int:shift_id>/signup/', views.signup_for_shift, name='signup-for-shift'),
    path('volunteer/signups/<int:signup_id>/cancel/', views.cancel_shift_signup, name='cancel-shift-signup'),
    path('volunteer/waitlists/<int:waitlist_id>/leave/', views.leave_waitlist, name='leave-waitlist'),
    path('logout/', views.PortalLogoutView.as_view(), name='logout'),
]
