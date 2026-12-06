from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LogoutView
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from events.models import Shift, ShiftSignup, Waitlist
from volunteers.forms import VolunteerProfileForm
from volunteers.models import (
    Coupon,
    CouponClaim,
    VolunteerProfile,
    VolunteerSkill,
    VolunteerTeam,
)

from .forms import PortalAuthenticationForm, VolunteerRegistrationForm
from .models import User


def _is_administrator(user):
    return user.is_active and (
        user.is_superuser
        or (user.is_staff and user.role == User.Role.ADMIN)
    )


def _is_volunteer(user):
    return (
        user.is_active
        and not user.is_staff
        and user.role == User.Role.VOLUNTEER
    )


def _portal_login(request, *, administrator):
    form = PortalAuthenticationForm(
        request=request,
        data=request.POST if request.method == 'POST' else None,
    )

    if request.method == 'POST' and form.is_valid():
        user = form.get_user()
        allowed = _is_administrator(user) if administrator else _is_volunteer(user)
        if allowed:
            login(request, user)
            default_url = reverse('admin:index') if administrator else reverse('volunteer-dashboard')
            next_url = request.POST.get('next') or request.GET.get('next', '')
            if url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect(default_url)
        form.add_error(None, 'These credentials are not valid for this sign-in portal.')

    return render(request, 'accounts/login.html', {
        'form': form,
        'administrator': administrator,
        'next_url': request.POST.get('next') or request.GET.get('next', ''),
    })


def administrator_login(request):
    return _portal_login(request, administrator=True)


def volunteer_login(request):
    return _portal_login(request, administrator=False)


def volunteer_register(request):
    form = VolunteerRegistrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            user = form.save()
            VolunteerProfile.objects.create(user=user)
        login(request, user)
        return redirect('volunteer-dashboard')

    return render(request, 'accounts/register.html', {'form': form})


@login_required(login_url='volunteer-login')
def volunteer_dashboard(request):
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    profile, _ = VolunteerProfile.objects.get_or_create(user=request.user)
    now = timezone.now()
    active_signups = ShiftSignup.objects.filter(
        volunteer=profile,
        status__in=('PENDING', 'APPROVED'),
        shift__end__gte=now,
    ).select_related('shift__zone__event').order_by('shift__start')
    waitlist_entries = Waitlist.objects.filter(
        volunteer=profile,
        shift__start__gte=now,
    ).select_related('shift__zone__event', 'shift').order_by('shift__start')
    opportunities = _open_shifts()[:3]
    for shift in opportunities:
        shift.open_spots = max(shift.capacity - shift.approved_count, 0)

    return render(request, 'accounts/volunteer_dashboard.html', {
        'profile': profile,
        'active_signups': active_signups,
        'waitlist_entries': waitlist_entries,
        'pending_count': active_signups.filter(status='PENDING').count(),
        'confirmed_count': active_signups.filter(status='APPROVED').count(),
        'skills_count': profile.skills.count(),
        'featured_opportunities': opportunities,
    })


def _open_shifts():
    return (
        Shift.objects
        .filter(
            start__gte=timezone.now(),
            zone__event__end_date__gte=timezone.localdate(),
        )
        .annotate(
            approved_count=Count(
                'signups',
                filter=Q(signups__status='APPROVED'),
            )
        )
        .select_related('zone__event')
        .prefetch_related('required_skills')
        .order_by('start')
    )


@login_required(login_url='volunteer-login')
def volunteer_opportunities(request):
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    query = request.GET.get('q', '').strip()[:100]
    shifts = _open_shifts()
    if query:
        shifts = shifts.filter(
            Q(zone__event__name__icontains=query)
            | Q(zone__event__description__icontains=query)
            | Q(zone__event__location__icontains=query)
            | Q(zone__name__icontains=query)
            | Q(description__icontains=query)
            | Q(required_skills__name__icontains=query)
        ).distinct()

    profile, _ = VolunteerProfile.objects.get_or_create(user=request.user)
    signup_statuses = dict(
        ShiftSignup.objects
        .filter(volunteer=profile, status__in=('PENDING', 'APPROVED'))
        .values_list('shift_id', 'status')
    )
    waitlisted_shift_ids = set(
        Waitlist.objects.filter(volunteer=profile).values_list('shift_id', flat=True)
    )
    shifts = list(shifts)
    for shift in shifts:
        shift.open_spots = max(shift.capacity - shift.approved_count, 0)
        shift.my_signup_status = signup_statuses.get(shift.pk)
        shift.is_waitlisted = shift.pk in waitlisted_shift_ids

    suggestions = set()
    for shift in _open_shifts()[:60]:
        for value in (
            shift.zone.event.name,
            shift.zone.name,
            shift.zone.event.location,
        ):
            if value:
                suggestions.add(value)
        suggestions.update(
            skill.name for skill in shift.required_skills.all()
        )

    return render(request, 'accounts/opportunities.html', {
        'shifts': shifts,
        'query': query,
        'search_suggestions': sorted(suggestions, key=str.casefold)[:30],
    })


@login_required(login_url='volunteer-login')
def volunteer_teams(request):
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    teams = VolunteerTeam.objects.prefetch_related('members__user')
    return render(request, 'accounts/teams.html', {'teams': teams})


@login_required(login_url='volunteer-login')
def volunteer_coupons(request):
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    coupons = Coupon.objects.filter(
        active=True,
        valid_until__gte=timezone.localdate(),
    )
    claimed_coupon_ids = set(
        CouponClaim.objects.filter(volunteer=request.user)
        .values_list('coupon_id', flat=True)
    )
    return render(request, 'accounts/coupons.html', {
        'coupons': coupons,
        'claimed_coupon_ids': claimed_coupon_ids,
    })


@login_required(login_url='volunteer-login')
def claim_coupon(request, coupon_id):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    coupon = get_object_or_404(
        Coupon,
        pk=coupon_id,
        active=True,
        valid_until__gte=timezone.localdate(),
    )
    _, created = CouponClaim.objects.get_or_create(
        volunteer=request.user,
        coupon=coupon,
    )
    if created:
        messages.success(request, f'{coupon.title} is now saved to your rewards.')
    else:
        messages.info(request, 'You have already saved this reward.')
    return redirect('volunteer-coupons')


@login_required(login_url='volunteer-login')
def edit_volunteer_profile(request):
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    profile, _ = VolunteerProfile.objects.get_or_create(user=request.user)
    form = VolunteerProfileForm(request.POST or None, instance=profile)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            profile = form.save()
            skill_names = form.cleaned_data['skills']
            skill_query = VolunteerSkill.objects.filter(volunteer=profile)
            if skill_names:
                skill_query.exclude(name__in=skill_names).delete()
            else:
                skill_query.delete()
            for name in skill_names:
                VolunteerSkill.objects.get_or_create(volunteer=profile, name=name)
        messages.success(request, 'Your volunteer profile has been updated.')
        return redirect('volunteer-dashboard')

    return render(request, 'accounts/profile_edit.html', {'form': form})


@login_required(login_url='volunteer-login')
def signup_for_shift(request, shift_id):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    try:
        with transaction.atomic():
            shift = get_object_or_404(
                Shift.objects.select_for_update().select_related('zone__event'),
                pk=shift_id,
                start__gte=timezone.now(),
                zone__event__end_date__gte=timezone.localdate(),
            )
            profile, _ = VolunteerProfile.objects.get_or_create(user=request.user)
            signup = ShiftSignup.objects.filter(
                volunteer=profile,
                shift=shift,
            ).first()
            if signup and signup.status in ('PENDING', 'APPROVED'):
                messages.info(request, 'You already have a request for this shift.')
                return redirect('volunteer-opportunities')

            waitlist_entry = Waitlist.objects.filter(
                volunteer=profile,
                shift=shift,
            ).first()
            approved_count = ShiftSignup.objects.filter(
                shift=shift,
                status='APPROVED',
            ).count()

            if approved_count >= shift.capacity:
                if waitlist_entry is None:
                    last_position = Waitlist.objects.filter(shift=shift).aggregate(
                        last_position=Max('position')
                    )['last_position'] or 0
                    Waitlist.objects.create(
                        volunteer=profile,
                        shift=shift,
                        position=last_position + 1,
                    )
                messages.success(request, 'That shift is full. You have been added to its waitlist.')
                return redirect('volunteer-opportunities')

            signup = signup or ShiftSignup(volunteer=profile, shift=shift)
            signup.status = 'PENDING'
            try:
                signup.full_clean()
            except ValidationError as error:
                messages.error(request, ' '.join(error.messages))
                return redirect('volunteer-opportunities')
            signup.save()
            if waitlist_entry:
                waitlist_entry.delete()
    except IntegrityError:
        messages.info(request, 'Your request was already received.')
        return redirect('volunteer-opportunities')

    messages.success(request, 'Your volunteer request has been sent to the organizer.')
    return redirect('volunteer-opportunities')


@login_required(login_url='volunteer-login')
def cancel_shift_signup(request, signup_id):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    profile = get_object_or_404(VolunteerProfile, user=request.user)
    signup = get_object_or_404(ShiftSignup, pk=signup_id, volunteer=profile)
    if signup.status in ('PENDING', 'APPROVED'):
        signup.status = 'CANCELLED'
        signup.save(update_fields=('status', 'updated_at'))
        messages.success(request, 'Your shift request has been cancelled.')
    else:
        messages.info(request, 'This shift request is already closed.')
    return redirect('volunteer-dashboard')


@login_required(login_url='volunteer-login')
def leave_waitlist(request, waitlist_id):
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    if not _is_volunteer(request.user):
        return render(request, 'accounts/access_denied.html', status=403)

    profile = get_object_or_404(VolunteerProfile, user=request.user)
    entry = get_object_or_404(Waitlist, pk=waitlist_id, volunteer=profile)
    entry.delete()
    messages.success(request, 'You have left the waitlist.')
    return redirect('volunteer-dashboard')


class PortalLogoutView(LogoutView):
    next_page = 'home'
